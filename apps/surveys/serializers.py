from __future__ import annotations

from rest_framework import serializers

from apps.surveys.models import Survey


class SurveyListSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.username")
    started_attempts = serializers.IntegerField(source="stats.started_attempts", read_only=True)
    completed_attempts = serializers.IntegerField(source="stats.completed_attempts", read_only=True)

    class Meta:
        model = Survey
        fields = (
            "id",
            "title",
            "description",
            "author",
            "question_count",
            "status",
            "started_attempts",
            "completed_attempts",
        )


class SurveyChoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    position = serializers.IntegerField()
    text = serializers.CharField()


class SurveyQuestionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    position = serializers.IntegerField()
    text = serializers.CharField()
    helper_text = serializers.CharField(allow_blank=True)
    choices = SurveyChoiceSerializer(many=True)


class SurveyProgressSerializer(serializers.Serializer):
    answered_questions = serializers.IntegerField()
    total_questions = serializers.IntegerField()
    current_question_number = serializers.IntegerField()
    percent_complete = serializers.IntegerField()
    status = serializers.CharField()


class SurveySummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    author = serializers.CharField()
    question_count = serializers.IntegerField()
    status = serializers.CharField()


class SurveyCompletionSerializer(serializers.Serializer):
    completed_at = serializers.DateTimeField(allow_null=True)
    elapsed_seconds = serializers.IntegerField()
    elapsed_display = serializers.CharField()


class NextQuestionPayloadSerializer(serializers.Serializer):
    survey = SurveySummarySerializer()
    attempt_id = serializers.IntegerField()
    completed = serializers.BooleanField()
    progress = SurveyProgressSerializer()
    question = SurveyQuestionSerializer(allow_null=True)
    completion = SurveyCompletionSerializer(allow_null=True)


class AnswerSubmissionSerializer(serializers.Serializer):
    choice_id = serializers.IntegerField(min_value=1)


class SurveyChoiceStatSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    text = serializers.CharField()
    position = serializers.IntegerField()
    responses_count = serializers.IntegerField()
    share_percent = serializers.FloatField()


class SurveyQuestionStatSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    position = serializers.IntegerField()
    text = serializers.CharField()
    responses_count = serializers.IntegerField()
    popular_choices = serializers.ListField(child=serializers.CharField())
    choices = SurveyChoiceStatSerializer(many=True)


class SurveyStatsSerializer(serializers.Serializer):
    survey = SurveySummarySerializer()
    started_attempts = serializers.IntegerField()
    completed_attempts = serializers.IntegerField()
    completion_rate = serializers.FloatField()
    average_completion_seconds = serializers.FloatField()
    average_completion_display = serializers.CharField()
    last_submission_at = serializers.DateTimeField(allow_null=True)
    questions = SurveyQuestionStatSerializer(many=True)
