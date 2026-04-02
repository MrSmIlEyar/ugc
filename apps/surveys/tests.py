from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.surveys.models import Survey, SurveyAttempt, SurveyChoice, SurveyQuestion


User = get_user_model()


class SurveyFlowApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username="author", password="secret12345")
        cls.respondent = User.objects.create_user(
            username="respondent",
            password="secret12345",
        )
        cls.survey = Survey.objects.create(
            title="Овощи",
            description="Проверка последовательного прохождения",
            author=cls.author,
        )
        cls.question_1 = SurveyQuestion.objects.create(
            survey=cls.survey,
            text="Ты любишь помидоры?",
            position=1,
        )
        cls.question_2 = SurveyQuestion.objects.create(
            survey=cls.survey,
            text="Ты любишь огурцы?",
            position=2,
        )
        cls.choice_1_yes = SurveyChoice.objects.create(
            question=cls.question_1,
            text="Да",
            position=1,
        )
        cls.choice_1_no = SurveyChoice.objects.create(
            question=cls.question_1,
            text="Нет",
            position=2,
        )
        cls.choice_2_yes = SurveyChoice.objects.create(
            question=cls.question_2,
            text="Да",
            position=1,
        )
        cls.choice_2_no = SurveyChoice.objects.create(
            question=cls.question_2,
            text="Нет",
            position=2,
        )
        cls.survey.question_count = 2
        cls.survey.status = Survey.Status.PUBLISHED
        cls.survey.save(update_fields=["question_count", "status", "published_at", "updated_at"])

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.respondent)

    def test_next_question_and_answer_submission_flow(self):
        next_question_url = reverse("surveys:api-next-question", kwargs={"pk": self.survey.pk})
        answer_url = reverse("surveys:api-answer", kwargs={"pk": self.survey.pk})

        response = self.client.get(next_question_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["question"]["id"], self.question_1.id)

        response = self.client.post(answer_url, {"choice_id": self.choice_1_yes.id}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["question"]["id"], self.question_2.id)

        response = self.client.post(answer_url, {"choice_id": self.choice_2_no.id}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["completed"])
        self.assertIsNotNone(response.json()["completion"])

        attempt = SurveyAttempt.objects.get(survey=self.survey, respondent=self.respondent)
        self.assertEqual(attempt.status, SurveyAttempt.Status.COMPLETED)
        self.assertEqual(attempt.answered_questions_count, 2)

    def test_stats_endpoint_is_author_only(self):
        stats_url = reverse("surveys:api-stats", kwargs={"pk": self.survey.pk})

        response = self.client.get(stats_url)
        self.assertEqual(response.status_code, 404)

        self.client.force_authenticate(self.author)
        response = self.client.get(stats_url)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["survey"]["id"], self.survey.id)
        self.assertEqual(len(payload["questions"]), 2)
