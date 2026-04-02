from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone


class SurveyQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Survey.Status.PUBLISHED)

    def with_overview(self):
        return self.select_related("author", "stats")


class Survey(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        PUBLISHED = "published", "Опубликован"

    title = models.CharField("Название", max_length=255)
    description = models.TextField("Описание", blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="surveys",
        verbose_name="Автор",
    )
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    question_count = models.PositiveIntegerField("Количество вопросов", default=0)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)
    published_at = models.DateTimeField("Опубликован", null=True, blank=True)

    objects = SurveyQuerySet.as_manager()

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [
            models.Index(fields=["author", "status"]),
            models.Index(fields=["status", "published_at"]),
        ]
        verbose_name = "Опрос"
        verbose_name_plural = "Опросы"

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
        elif self.status == self.Status.DRAFT:
            self.published_at = None

        is_new = self._state.adding
        super().save(*args, **kwargs)

        if is_new:
            SurveyStatistic.objects.get_or_create(survey=self)

    @property
    def can_edit_structure(self) -> bool:
        stats = getattr(self, "stats", None)
        started_attempts = stats.started_attempts if stats else 0
        return started_attempts == 0


class SurveyStatistic(models.Model):
    survey = models.OneToOneField(
        Survey,
        on_delete=models.CASCADE,
        related_name="stats",
        verbose_name="Опрос",
    )
    started_attempts = models.PositiveBigIntegerField("Начатые прохождения", default=0)
    completed_attempts = models.PositiveBigIntegerField("Завершенные прохождения", default=0)
    total_completion_seconds = models.PositiveBigIntegerField(
        "Суммарное время прохождения",
        default=0,
    )
    last_submission_at = models.DateTimeField("Последний ответ", null=True, blank=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)

    class Meta:
        verbose_name = "Статистика опроса"
        verbose_name_plural = "Статистика опросов"

    def __str__(self) -> str:
        return f"Статистика: {self.survey_id}"


class SurveyQuestion(models.Model):
    survey = models.ForeignKey(
        Survey,
        on_delete=models.CASCADE,
        related_name="questions",
        verbose_name="Опрос",
    )
    text = models.CharField("Текст вопроса", max_length=500)
    helper_text = models.TextField("Подсказка", blank=True)
    position = models.PositiveIntegerField("Порядок", default=1)
    responses_count = models.PositiveBigIntegerField("Количество ответов", default=0)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["survey", "position"],
                name="unique_question_position_per_survey",
            )
        ]
        indexes = [
            models.Index(fields=["survey", "position"]),
        ]
        verbose_name = "Вопрос"
        verbose_name_plural = "Вопросы"

    def __str__(self) -> str:
        return f"{self.position}. {self.text}"


class SurveyChoice(models.Model):
    question = models.ForeignKey(
        SurveyQuestion,
        on_delete=models.CASCADE,
        related_name="choices",
        verbose_name="Вопрос",
    )
    text = models.CharField("Вариант ответа", max_length=255)
    position = models.PositiveIntegerField("Порядок", default=1)
    responses_count = models.PositiveBigIntegerField("Количество выборов", default=0)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["question", "position"],
                name="unique_choice_position_per_question",
            )
        ]
        indexes = [
            models.Index(fields=["question", "position"]),
        ]
        verbose_name = "Вариант ответа"
        verbose_name_plural = "Варианты ответов"

    def __str__(self) -> str:
        return self.text


class SurveyAttempt(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "В процессе"
        COMPLETED = "completed", "Завершено"

    survey = models.ForeignKey(
        Survey,
        on_delete=models.CASCADE,
        related_name="attempts",
        verbose_name="Опрос",
    )
    respondent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="survey_attempts",
        verbose_name="Пользователь",
    )
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )
    last_answered_position = models.PositiveIntegerField("Последняя позиция", default=0)
    answered_questions_count = models.PositiveIntegerField("Отвечено вопросов", default=0)
    elapsed_seconds = models.PositiveIntegerField("Время прохождения", default=0)
    started_at = models.DateTimeField("Начато", auto_now_add=True)
    completed_at = models.DateTimeField("Завершено", null=True, blank=True)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["survey", "respondent"],
                name="unique_attempt_per_user_and_survey",
            )
        ]
        indexes = [
            models.Index(fields=["respondent", "status"]),
            models.Index(fields=["survey", "status"]),
        ]
        verbose_name = "Прохождение опроса"
        verbose_name_plural = "Прохождения опросов"

    def __str__(self) -> str:
        return f"{self.respondent} -> {self.survey}"


class SurveyResponse(models.Model):
    attempt = models.ForeignKey(
        SurveyAttempt,
        on_delete=models.CASCADE,
        related_name="responses",
        verbose_name="Прохождение",
    )
    question = models.ForeignKey(
        SurveyQuestion,
        on_delete=models.CASCADE,
        related_name="responses",
        verbose_name="Вопрос",
    )
    choice = models.ForeignKey(
        SurveyChoice,
        on_delete=models.CASCADE,
        related_name="responses",
        verbose_name="Вариант ответа",
    )
    answered_at = models.DateTimeField("Ответ получен", auto_now_add=True)

    class Meta:
        ordering = ["answered_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["attempt", "question"],
                name="unique_response_per_attempt_and_question",
            )
        ]
        indexes = [
            models.Index(fields=["attempt", "question"]),
            models.Index(fields=["question", "choice"]),
        ]
        verbose_name = "Ответ"
        verbose_name_plural = "Ответы"

    def __str__(self) -> str:
        return f"Ответ {self.choice_id} на вопрос {self.question_id}"
