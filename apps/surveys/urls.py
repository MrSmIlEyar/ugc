"""Routing for survey pages and APIs."""

from django.urls import path

from apps.surveys import views


app_name = "surveys"


urlpatterns = [
    path("", views.HomePageView.as_view(), name="home"),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("surveys/new/", views.SurveyCreateView.as_view(), name="survey-create"),
    path("surveys/<int:pk>/", views.SurveyDetailView.as_view(), name="survey-detail"),
    path("surveys/<int:pk>/edit/", views.SurveyUpdateView.as_view(), name="survey-edit"),
    path("surveys/<int:pk>/builder/", views.SurveyBuilderView.as_view(), name="survey-builder"),
    path(
        "surveys/<int:survey_pk>/questions/new/",
        views.SurveyQuestionCreateView.as_view(),
        name="question-create",
    ),
    path(
        "surveys/<int:survey_pk>/questions/<int:question_pk>/edit/",
        views.SurveyQuestionUpdateView.as_view(),
        name="question-edit",
    ),
    path(
        "surveys/<int:survey_pk>/questions/<int:question_pk>/delete/",
        views.SurveyQuestionDeleteView.as_view(),
        name="question-delete",
    ),
    path("surveys/<int:pk>/take/", views.SurveyTakeView.as_view(), name="survey-take"),
    path("surveys/<int:pk>/stats/", views.SurveyStatsPageView.as_view(), name="survey-stats"),
    path("api/surveys/", views.SurveyListApiView.as_view(), name="api-survey-list"),
    path(
        "api/surveys/<int:pk>/next-question/",
        views.SurveyNextQuestionView.as_view(),
        name="api-next-question",
    ),
    path(
        "api/surveys/<int:pk>/answers/",
        views.SurveyAnswerApiView.as_view(),
        name="api-answer",
    ),
    path(
        "api/surveys/<int:pk>/stats/",
        views.SurveyStatsApiView.as_view(),
        name="api-stats",
    ),
]
