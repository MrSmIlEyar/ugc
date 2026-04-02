from __future__ import annotations

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.surveys.models import Survey, SurveyChoice, SurveyQuestion


User = get_user_model()


class SignUpForm(UserCreationForm):
    email = forms.EmailField(label="Email", required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class SurveyForm(forms.ModelForm):
    class Meta:
        model = Survey
        fields = ("title", "description", "status")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get("status")

        if status == Survey.Status.PUBLISHED:
            if not self.instance.pk:
                self.add_error(
                    "status",
                    "Сначала сохраните опрос как черновик и добавьте вопросы.",
                )
                return cleaned_data

            if self.instance.question_count == 0:
                self.add_error("status", "Нельзя публиковать опрос без вопросов.")

            broken_questions = [
                question.position
                for question in self.instance.questions.prefetch_related("choices")
                if question.choices.count() < 2
            ]
            if broken_questions:
                self.add_error(
                    "status",
                    "У каждого вопроса должно быть минимум два варианта ответа.",
                )

        return cleaned_data


class SurveyQuestionForm(forms.ModelForm):
    class Meta:
        model = SurveyQuestion
        fields = ("text", "helper_text", "position")
        widgets = {
            "helper_text": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, survey: Survey | None = None, **kwargs):
        self.survey = survey
        super().__init__(*args, **kwargs)

    def clean_position(self):
        position = self.cleaned_data["position"]
        if (
            self.survey
            and self.survey.questions.exclude(pk=self.instance.pk)
            .filter(position=position)
            .exists()
        ):
            raise forms.ValidationError("Вопрос с таким порядком уже существует.")
        return position


class SurveyChoiceForm(forms.ModelForm):
    class Meta:
        model = SurveyChoice
        fields = ("text", "position")


class BaseSurveyChoiceFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()

        positions: set[int] = set()
        active_forms = 0
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or not form.cleaned_data:
                continue
            if self.can_delete and self._should_delete_form(form):
                continue
            active_forms += 1
            position = form.cleaned_data.get("position")
            if position in positions:
                raise forms.ValidationError("Порядок вариантов ответа должен быть уникальным.")
            positions.add(position)

        if active_forms < 2:
            raise forms.ValidationError("Для вопроса нужно минимум два варианта ответа.")


SurveyChoiceFormSet = inlineformset_factory(
    SurveyQuestion,
    SurveyChoice,
    form=SurveyChoiceForm,
    formset=BaseSurveyChoiceFormSet,
    extra=2,
    can_delete=True,
)


class SurveyAnswerForm(forms.Form):
    choice = forms.ModelChoiceField(
        label="Вариант ответа",
        queryset=SurveyChoice.objects.none(),
        empty_label=None,
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, question: SurveyQuestion, **kwargs):
        super().__init__(*args, **kwargs)
        self.question = question
        self.fields["choice"].queryset = question.choices.order_by("position")
