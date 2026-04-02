from __future__ import annotations

from typing import Any

from django.core.cache import cache
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404

from apps.surveys.models import (
    Survey,
    SurveyAttempt,
    SurveyChoice,
    SurveyQuestion,
    SurveyStatistic,
)
from apps.surveys.services import SurveyCacheService


def format_duration(seconds: float) -> str:
    whole_seconds = int(seconds or 0)
    if whole_seconds < 60:
        return f"{whole_seconds} сек."
    minutes, remaining_seconds = divmod(whole_seconds, 60)
    if minutes < 60:
        return f"{minutes} мин. {remaining_seconds} сек."
    hours, remaining_minutes = divmod(minutes, 60)
    return f"{hours} ч. {remaining_minutes} мин."


def get_author_survey(user, survey_id: int) -> Survey:
    return get_object_or_404(
        Survey.objects.with_overview().prefetch_related(
            Prefetch(
                "questions",
                queryset=SurveyQuestion.objects.prefetch_related(
                    Prefetch("choices", queryset=SurveyChoice.objects.order_by("position"))
                ).order_by("position"),
            )
        ),
        pk=survey_id,
        author=user,
    )


def get_participant_survey(user, survey_id: int) -> Survey:
    survey = get_object_or_404(Survey.objects.with_overview(), pk=survey_id)
    if survey.status != Survey.Status.PUBLISHED and survey.author_id != user.id:
        raise Http404("Опрос не найден.")
    return survey


def get_public_survey(request_user, survey_id: int) -> Survey:
    survey = get_object_or_404(Survey.objects.with_overview(), pk=survey_id)
    if survey.status == Survey.Status.PUBLISHED:
        return survey
    if request_user.is_authenticated and survey.author_id == request_user.id:
        return survey
    raise Http404("Опрос не найден.")


def published_surveys_queryset():
    return Survey.objects.published().with_overview().order_by("-published_at", "-id")


def authored_surveys_queryset(user):
    return (
        Survey.objects.with_overview()
        .filter(author=user)
        .prefetch_related(
            Prefetch("questions", queryset=SurveyQuestion.objects.order_by("position"))
        )
        .order_by("-updated_at", "-id")
    )


def user_attempts_queryset(user):
    return (
        SurveyAttempt.objects.select_related("survey")
        .filter(respondent=user)
        .order_by("-updated_at", "-id")
    )


def get_user_attempt_map(user, surveys) -> dict[int, SurveyAttempt]:
    if not user.is_authenticated:
        return {}
    survey_ids = [survey.id for survey in surveys]
    attempts = SurveyAttempt.objects.filter(
        respondent=user,
        survey_id__in=survey_ids,
    ).select_related("survey")
    return {attempt.survey_id: attempt for attempt in attempts}


def build_next_question_payload(
    survey: Survey,
    attempt: SurveyAttempt,
    question: SurveyQuestion | None,
) -> dict[str, Any]:
    total_questions = survey.question_count or survey.questions.count()
    current_number = min(attempt.answered_questions_count + 1, total_questions or 1)
    progress_percent = 100 if not total_questions else int(
        (attempt.answered_questions_count / total_questions) * 100
    )

    payload = {
        "survey": {
            "id": survey.id,
            "title": survey.title,
            "author": survey.author.username,
            "author_id": survey.author_id,
            "question_count": total_questions,
            "status": survey.status,
        },
        "attempt_id": attempt.id,
        "completed": question is None,
        "progress": {
            "answered_questions": attempt.answered_questions_count,
            "total_questions": total_questions,
            "current_question_number": current_number,
            "percent_complete": progress_percent,
            "status": attempt.status,
        },
        "question": None,
        "completion": None,
    }

    if question is None:
        payload["completion"] = {
            "completed_at": attempt.completed_at,
            "elapsed_seconds": attempt.elapsed_seconds,
            "elapsed_display": format_duration(attempt.elapsed_seconds),
        }
        return payload

    payload["question"] = {
        "id": question.id,
        "position": question.position,
        "text": question.text,
        "helper_text": question.helper_text,
        "choices": [
            {
                "id": choice.id,
                "position": choice.position,
                "text": choice.text,
            }
            for choice in question.choices.all()
        ],
    }
    return payload


def build_survey_stats_payload(survey: Survey) -> dict[str, Any]:
    cache_key = SurveyCacheService.STATS_KEY.format(survey_id=survey.id)
    cached_payload = cache.get(cache_key)
    if cached_payload is not None:
        return cached_payload

    survey = (
        Survey.objects.with_overview()
        .prefetch_related(
            Prefetch(
                "questions",
                queryset=SurveyQuestion.objects.prefetch_related(
                    Prefetch("choices", queryset=SurveyChoice.objects.order_by("position"))
                ).order_by("position"),
            )
        )
        .get(pk=survey.pk)
    )
    stats, _ = SurveyStatistic.objects.get_or_create(survey=survey)

    completion_rate = (
        round((stats.completed_attempts / stats.started_attempts) * 100, 2)
        if stats.started_attempts
        else 0
    )
    average_completion_seconds = (
        stats.total_completion_seconds / stats.completed_attempts
        if stats.completed_attempts
        else 0
    )

    questions_payload = []
    for question in survey.questions.all():
        choices = list(question.choices.all())
        top_count = max((choice.responses_count for choice in choices), default=0)
        choices_payload = []
        popular_choices = []
        for choice in choices:
            share = (
                round((choice.responses_count / question.responses_count) * 100, 2)
                if question.responses_count
                else 0
            )
            if top_count and choice.responses_count == top_count:
                popular_choices.append(choice.text)
            choices_payload.append(
                {
                    "id": choice.id,
                    "text": choice.text,
                    "position": choice.position,
                    "responses_count": choice.responses_count,
                    "share_percent": share,
                }
            )

        questions_payload.append(
            {
                "id": question.id,
                "position": question.position,
                "text": question.text,
                "responses_count": question.responses_count,
                "popular_choices": popular_choices,
                "choices": choices_payload,
            }
        )

    payload = {
        "survey": {
            "id": survey.id,
            "title": survey.title,
            "author": survey.author.username,
            "question_count": survey.question_count,
            "status": survey.status,
        },
        "started_attempts": stats.started_attempts,
        "completed_attempts": stats.completed_attempts,
        "completion_rate": completion_rate,
        "average_completion_seconds": round(average_completion_seconds, 2),
        "average_completion_display": format_duration(average_completion_seconds),
        "last_submission_at": stats.last_submission_at,
        "questions": questions_payload,
    }
    cache.set(cache_key, payload, 30)
    return payload
