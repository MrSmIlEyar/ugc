from django.contrib import admin

from apps.surveys.models import (
    Survey,
    SurveyAttempt,
    SurveyChoice,
    SurveyQuestion,
    SurveyResponse,
    SurveyStatistic,
)


class SurveyQuestionInline(admin.TabularInline):
    model = SurveyQuestion
    extra = 0
    fields = ("position", "text", "responses_count")
    readonly_fields = ("responses_count",)


@admin.register(Survey)
class SurveyAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "author",
        "status",
        "question_count",
        "created_at",
        "published_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("title", "description", "author__username")
    inlines = [SurveyQuestionInline]


@admin.register(SurveyQuestion)
class SurveyQuestionAdmin(admin.ModelAdmin):
    list_display = ("id", "survey", "position", "text", "responses_count")
    list_filter = ("survey",)
    search_fields = ("text",)
    autocomplete_fields = ("survey",)


@admin.register(SurveyChoice)
class SurveyChoiceAdmin(admin.ModelAdmin):
    list_display = ("id", "question", "position", "text", "responses_count")
    list_filter = ("question__survey",)
    search_fields = ("text", "question__text")
    autocomplete_fields = ("question",)


@admin.register(SurveyAttempt)
class SurveyAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "survey",
        "respondent",
        "status",
        "answered_questions_count",
        "started_at",
        "completed_at",
    )
    list_filter = ("status", "started_at")
    autocomplete_fields = ("survey", "respondent")
    search_fields = ("survey__title", "respondent__username")


@admin.register(SurveyResponse)
class SurveyResponseAdmin(admin.ModelAdmin):
    list_display = ("id", "attempt", "question", "choice", "answered_at")
    list_filter = ("question__survey",)
    autocomplete_fields = ("attempt", "question", "choice")


@admin.register(SurveyStatistic)
class SurveyStatisticAdmin(admin.ModelAdmin):
    list_display = (
        "survey",
        "started_attempts",
        "completed_attempts",
        "total_completion_seconds",
        "last_submission_at",
    )
    autocomplete_fields = ("survey",)
