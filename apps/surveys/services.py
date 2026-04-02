from __future__ import annotations

from dataclasses import dataclass

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F, Max, Prefetch
from django.utils import timezone

from apps.surveys.models import (
    Survey,
    SurveyAttempt,
    SurveyChoice,
    SurveyQuestion,
    SurveyResponse,
    SurveyStatistic,
)


class SurveyFlowError(Exception):
    """Вызывается, когда пользователь пытается ответить на вопрос в неправильном порядке."""


class SurveyStructureLockedError(Exception):
    """Вызывается, когда пользователь пытается изменить структуру опроса после начала ответов."""


@dataclass(frozen=True)
class SubmissionResult:
    attempt: SurveyAttempt
    next_question: SurveyQuestion | None


class SurveyCacheService:
    STATS_KEY = "survey:{survey_id}:stats"

    @classmethod
    def invalidate(cls, survey_id: int) -> None:
        cache.delete(cls.STATS_KEY.format(survey_id=survey_id))


class SurveyBuilderService:
    @staticmethod
    def ensure_editable(survey: Survey) -> None:
        if not survey.can_edit_structure:
            raise SurveyStructureLockedError(
                "Нельзя менять структуру опроса после начала ответов пользователей."
            )

    @staticmethod
    def refresh_question_count(survey_id: int) -> None:
        question_count = SurveyQuestion.objects.filter(survey_id=survey_id).count()
        Survey.objects.filter(pk=survey_id).update(
            question_count=question_count,
            updated_at=timezone.now(),
        )
        SurveyCacheService.invalidate(survey_id)

    @staticmethod
    def next_question_position(survey_id: int) -> int:
        current_max = (
            SurveyQuestion.objects.filter(survey_id=survey_id)
            .aggregate(value=Max("position"))
            .get("value")
        )
        return (current_max or 0) + 1


class SurveyFlowService:
    @staticmethod
    def get_or_create_attempt(survey: Survey, respondent) -> tuple[SurveyAttempt, bool]:
        SurveyStatistic.objects.get_or_create(survey=survey)
        try:
            attempt, created = SurveyAttempt.objects.get_or_create(
                survey=survey,
                respondent=respondent,
            )
        except IntegrityError:
            attempt = SurveyAttempt.objects.get(survey=survey, respondent=respondent)
            created = False

        if created:
            SurveyStatistic.objects.filter(survey=survey).update(
                started_attempts=F("started_attempts") + 1,
            )
            SurveyCacheService.invalidate(survey.pk)

        return attempt, created

    @staticmethod
    def get_next_question(survey: Survey, attempt: SurveyAttempt) -> SurveyQuestion | None:
        if attempt.status == SurveyAttempt.Status.COMPLETED:
            return None

        return (
            SurveyQuestion.objects.filter(
                survey=survey,
                position__gt=attempt.last_answered_position,
            )
            .order_by("position")
            .prefetch_related(
                Prefetch(
                    "choices",
                    queryset=SurveyChoice.objects.order_by("position"),
                )
            )
            .first()
        )

    @classmethod
    def submit_answer(
        cls,
        attempt: SurveyAttempt,
        question: SurveyQuestion,
        choice: SurveyChoice,
    ) -> SubmissionResult:
        with transaction.atomic():
            locked_attempt = (
                SurveyAttempt.objects.select_for_update()
                .select_related("survey")
                .get(pk=attempt.pk)
            )

            if locked_attempt.status == SurveyAttempt.Status.COMPLETED:
                raise SurveyFlowError("Опрос уже завершен.")

            expected_question = (
                SurveyQuestion.objects.filter(
                    survey=locked_attempt.survey,
                    position__gt=locked_attempt.last_answered_position,
                )
                .order_by("position")
                .first()
            )

            if expected_question is None:
                raise SurveyFlowError("Следующий вопрос не найден.")

            if expected_question.pk != question.pk:
                raise SurveyFlowError("Нельзя отвечать на вопросы вне текущего порядка.")

            if choice.question_id != question.pk:
                raise SurveyFlowError("Вариант ответа не принадлежит текущему вопросу.")

            try:
                SurveyResponse.objects.create(
                    attempt=locked_attempt,
                    question=question,
                    choice=choice,
                )
            except IntegrityError as exc:
                raise SurveyFlowError(
                    "Ответ на этот вопрос уже был сохранен."
                ) from exc

            SurveyChoice.objects.filter(pk=choice.pk).update(
                responses_count=F("responses_count") + 1,
            )
            SurveyQuestion.objects.filter(pk=question.pk).update(
                responses_count=F("responses_count") + 1,
            )

            locked_attempt.last_answered_position = question.position
            locked_attempt.answered_questions_count += 1

            total_questions = (
                locked_attempt.survey.question_count
                or SurveyQuestion.objects.filter(survey=locked_attempt.survey).count()
            )

            update_fields = [
                "last_answered_position",
                "answered_questions_count",
                "updated_at",
            ]

            if locked_attempt.answered_questions_count >= total_questions:
                locked_attempt.status = SurveyAttempt.Status.COMPLETED
                locked_attempt.completed_at = timezone.now()
                locked_attempt.elapsed_seconds = max(
                    1,
                    int((locked_attempt.completed_at - locked_attempt.started_at).total_seconds()),
                )
                update_fields.extend(["status", "completed_at", "elapsed_seconds"])

                SurveyStatistic.objects.get_or_create(survey=locked_attempt.survey)
                SurveyStatistic.objects.filter(survey=locked_attempt.survey).update(
                    completed_attempts=F("completed_attempts") + 1,
                    total_completion_seconds=F("total_completion_seconds")
                    + locked_attempt.elapsed_seconds,
                    last_submission_at=locked_attempt.completed_at,
                )

            locked_attempt.save(update_fields=update_fields)

        SurveyCacheService.invalidate(locked_attempt.survey_id)
        next_question = cls.get_next_question(locked_attempt.survey, locked_attempt)
        return SubmissionResult(attempt=locked_attempt, next_question=next_question)
