from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.surveys.forms import (
    SignUpForm,
    SurveyAnswerForm,
    SurveyChoiceFormSet,
    SurveyForm,
    SurveyQuestionForm,
)
from apps.surveys.models import Survey, SurveyAttempt, SurveyChoice, SurveyQuestion
from apps.surveys.selectors import (
    authored_surveys_queryset,
    build_next_question_payload,
    build_survey_stats_payload,
    get_author_survey,
    get_participant_survey,
    get_public_survey,
    get_user_attempt_map,
    published_surveys_queryset,
    user_attempts_queryset,
)
from apps.surveys.serializers import (
    AnswerSubmissionSerializer,
    NextQuestionPayloadSerializer,
    SurveyListSerializer,
    SurveyStatsSerializer,
)
from apps.surveys.services import (
    SurveyBuilderService,
    SurveyCacheService,
    SurveyFlowError,
    SurveyFlowService,
    SurveyStructureLockedError,
)


class SignUpView(SuccessMessageMixin, CreateView):
    template_name = "registration/signup.html"
    form_class = SignUpForm
    success_url = reverse_lazy("login")
    success_message = "Аккаунт создан. Теперь можно войти и работать с опросами."


class HomePageView(ListView):
    template_name = "surveys/home.html"
    context_object_name = "surveys"
    paginate_by = 12

    def get_queryset(self):
        return published_surveys_queryset()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        surveys = list(context["surveys"])
        attempts_map = get_user_attempt_map(self.request.user, surveys)
        context["survey_cards"] = [
            {
                "survey": survey,
                "attempt": attempts_map.get(survey.id),
            }
            for survey in surveys
        ]
        return context


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "surveys/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["authored_surveys"] = authored_surveys_queryset(self.request.user)
        context["respondent_attempts"] = user_attempts_queryset(self.request.user)
        return context


class SurveyCreateView(LoginRequiredMixin, SuccessMessageMixin, CreateView):
    template_name = "surveys/survey_form.html"
    form_class = SurveyForm
    success_message = "Черновик опроса создан."

    def form_valid(self, form):
        form.instance.author = self.request.user
        response = super().form_valid(form)
        SurveyCacheService.invalidate(self.object.pk)
        return response

    def get_success_url(self):
        return reverse("surveys:survey-builder", kwargs={"pk": self.object.pk})


class SurveyUpdateView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    template_name = "surveys/survey_form.html"
    form_class = SurveyForm
    success_message = "Опрос сохранен."

    def get_object(self, queryset=None):
        return get_author_survey(self.request.user, self.kwargs["pk"])

    def get_success_url(self):
        return reverse("surveys:survey-builder", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        response = super().form_valid(form)
        SurveyCacheService.invalidate(self.object.pk)
        return response


class SurveyBuilderView(LoginRequiredMixin, DetailView):
    template_name = "surveys/survey_builder.html"
    context_object_name = "survey"

    def get_object(self, queryset=None):
        return get_author_survey(self.request.user, self.kwargs["pk"])


class SurveyQuestionFormMixin(LoginRequiredMixin, View):
    template_name = "surveys/question_form.html"

    def get_survey(self) -> Survey:
        return get_author_survey(self.request.user, self.kwargs["survey_pk"])

    def get_question(self, survey: Survey) -> SurveyQuestion | None:
        question_pk = self.kwargs.get("question_pk")
        if question_pk is None:
            return None
        return get_object_or_404(survey.questions, pk=question_pk)

    def build_forms(self, survey: Survey, question: SurveyQuestion | None, data=None):
        instance = question or SurveyQuestion(
            survey=survey,
            position=SurveyBuilderService.next_question_position(survey.pk),
        )
        form = SurveyQuestionForm(data=data, instance=instance, survey=survey)
        formset = SurveyChoiceFormSet(data=data, instance=instance)
        return form, formset

    def render_form(
        self,
        request: HttpRequest,
        survey: Survey,
        question: SurveyQuestion | None,
        form: SurveyQuestionForm,
        formset: SurveyChoiceFormSet,
    ) -> HttpResponse:
        return render(
            request,
            self.template_name,
            {
                "survey": survey,
                "question": question,
                "form": form,
                "formset": formset,
                "is_edit": question is not None,
            },
        )

    def get(self, request: HttpRequest, *args, **kwargs):
        survey = self.get_survey()
        question = self.get_question(survey)
        form, formset = self.build_forms(survey, question)
        return self.render_form(request, survey, question, form, formset)

    def post(self, request: HttpRequest, *args, **kwargs):
        survey = self.get_survey()
        question = self.get_question(survey)
        form, formset = self.build_forms(survey, question, data=request.POST)

        try:
            SurveyBuilderService.ensure_editable(survey)
        except SurveyStructureLockedError as exc:
            messages.error(request, str(exc))
            return redirect("surveys:survey-builder", pk=survey.pk)

        if form.is_valid() and formset.is_valid():
            try:
                with transaction.atomic():
                    question = form.save(commit=False)
                    question.survey = survey
                    question.save()
                    formset.instance = question
                    formset.save()
                    SurveyBuilderService.refresh_question_count(survey.pk)
            except IntegrityError:
                form.add_error("position", "Позиция вопроса уже занята.")
            else:
                messages.success(
                    request,
                    "Вопрос сохранен." if self.kwargs.get("question_pk") else "Вопрос добавлен.",
                )
                return redirect("surveys:survey-builder", pk=survey.pk)

        return self.render_form(request, survey, question, form, formset)


class SurveyQuestionCreateView(SurveyQuestionFormMixin):
    pass


class SurveyQuestionUpdateView(SurveyQuestionFormMixin):
    pass


class SurveyQuestionDeleteView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, *args, **kwargs):
        survey = get_author_survey(request.user, self.kwargs["survey_pk"])
        question = get_object_or_404(survey.questions, pk=self.kwargs["question_pk"])

        try:
            SurveyBuilderService.ensure_editable(survey)
        except SurveyStructureLockedError as exc:
            messages.error(request, str(exc))
            return redirect("surveys:survey-builder", pk=survey.pk)

        question.delete()
        SurveyBuilderService.refresh_question_count(survey.pk)
        messages.success(request, "Вопрос удален.")
        return redirect("surveys:survey-builder", pk=survey.pk)


class SurveyDetailView(DetailView):
    template_name = "surveys/survey_detail.html"
    context_object_name = "survey"

    def get_object(self, queryset=None):
        return get_public_survey(self.request.user, self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = None
        if self.request.user.is_authenticated:
            attempt = SurveyAttempt.objects.filter(
                survey=context["survey"],
                respondent=self.request.user,
            ).first()
        context["attempt"] = attempt
        return context


class SurveyTakeView(LoginRequiredMixin, View):
    template_name = "surveys/survey_take.html"
    completion_template_name = "surveys/survey_complete.html"

    def get_survey(self) -> Survey:
        return get_participant_survey(self.request.user, self.kwargs["pk"])

    def _render_payload(
        self,
        request: HttpRequest,
        survey: Survey,
        attempt: SurveyAttempt,
        question: SurveyQuestion | None,
        form: SurveyAnswerForm | None = None,
    ) -> HttpResponse:
        payload = build_next_question_payload(survey, attempt, question)
        payload["survey_obj"] = survey
        payload["attempt"] = attempt
        payload["form"] = form
        payload["question_obj"] = question
        template = self.completion_template_name if question is None else self.template_name
        return render(request, template, payload)

    def get(self, request: HttpRequest, *args, **kwargs):
        survey = self.get_survey()
        if survey.question_count == 0:
            messages.warning(request, "В этом опросе пока нет вопросов.")
            return redirect("surveys:survey-detail", pk=survey.pk)

        attempt, _ = SurveyFlowService.get_or_create_attempt(survey, request.user)
        question = SurveyFlowService.get_next_question(survey, attempt)
        form = SurveyAnswerForm(question=question) if question else None
        return self._render_payload(request, survey, attempt, question, form)

    def post(self, request: HttpRequest, *args, **kwargs):
        survey = self.get_survey()
        attempt, _ = SurveyFlowService.get_or_create_attempt(survey, request.user)
        question = SurveyFlowService.get_next_question(survey, attempt)

        if question is None:
            messages.info(request, "Опрос уже завершен.")
            return self._render_payload(request, survey, attempt, None)

        form = SurveyAnswerForm(request.POST, question=question)
        if not form.is_valid():
            return self._render_payload(request, survey, attempt, question, form)

        choice = form.cleaned_data["choice"]
        try:
            SurveyFlowService.submit_answer(attempt, question, choice)
        except SurveyFlowError as exc:
            form.add_error(None, str(exc))
            return self._render_payload(request, survey, attempt, question, form)

        return redirect("surveys:survey-take", pk=survey.pk)


class SurveyStatsPageView(LoginRequiredMixin, TemplateView):
    template_name = "surveys/survey_stats.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        survey = get_author_survey(self.request.user, self.kwargs["pk"])
        context.update(build_survey_stats_payload(survey))
        return context


class SurveyListApiView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = SurveyListSerializer

    def get_queryset(self):
        return published_surveys_queryset()


class SurveyNextQuestionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int):
        survey = get_participant_survey(request.user, pk)
        if survey.question_count == 0:
            return Response(
                {"detail": "В опросе нет вопросов."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attempt, _ = SurveyFlowService.get_or_create_attempt(survey, request.user)
        question = SurveyFlowService.get_next_question(survey, attempt)
        payload = build_next_question_payload(survey, attempt, question)
        serializer = NextQuestionPayloadSerializer(payload)
        return Response(serializer.data)


class SurveyAnswerApiView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        survey = get_participant_survey(request.user, pk)
        attempt, _ = SurveyFlowService.get_or_create_attempt(survey, request.user)
        question = SurveyFlowService.get_next_question(survey, attempt)
        if question is None:
            payload = build_next_question_payload(survey, attempt, None)
            serializer = NextQuestionPayloadSerializer(payload)
            return Response(serializer.data, status=status.HTTP_200_OK)

        serializer = AnswerSubmissionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        choice = get_object_or_404(SurveyChoice, pk=serializer.validated_data["choice_id"])
        try:
            result = SurveyFlowService.submit_answer(attempt, question, choice)
        except SurveyFlowError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payload = build_next_question_payload(
            survey,
            result.attempt,
            result.next_question,
        )
        response_serializer = NextQuestionPayloadSerializer(payload)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class SurveyStatsApiView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int):
        survey = get_author_survey(request.user, pk)
        payload = build_survey_stats_payload(survey)
        serializer = SurveyStatsSerializer(payload)
        return Response(serializer.data)
