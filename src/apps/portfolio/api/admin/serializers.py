"""
Serializers for the dashboard. Writes accept JSON or multipart (for uploads): send an empty
value for a file field to remove the file, omit it to keep the current one.
"""

import json

from django.db import transaction
from rest_framework import serializers

from apps.portfolio.media import absolute
from apps.portfolio.models import (
    Certification,
    Company,
    ContactMessage,
    ContactSubject,
    Education,
    Experience,
    ImpactMetric,
    Lab,
    Profile,
    Project,
    Skill,
    SkillGroup,
    SocialLink,
    Testimonial,
    split_commas,
    split_lines,
)
from apps.portfolio.periods import PRECISIONS

# ---------- Field helpers ----------


class JoinedListField(serializers.Field):
    """A list in the API, stored as one comma- or newline-separated text column."""

    def __init__(self, separator=", ", **kwargs):
        self.separator = separator
        super().__init__(**kwargs)

    def to_representation(self, value):
        return split_lines(value) if self.separator == "\n" else split_commas(value)

    def to_internal_value(self, data):
        if isinstance(data, str):
            try:
                data = json.loads(data)  # multipart forms send lists as JSON text
            except ValueError:
                data = split_lines(data) if self.separator == "\n" else split_commas(data)
        if not isinstance(data, list):
            raise serializers.ValidationError("Expected a list.")
        items = [str(item).strip() for item in data if str(item).strip()]
        return self.separator.join(items)


class FileCleanupMixin(serializers.ModelSerializer):
    """Delete the old file from storage when a file field is replaced or cleared."""

    def update(self, instance, validated_data):
        for field in instance._meta.get_fields():
            if getattr(field, "upload_to", None) is None or field.name not in validated_data:
                continue
            old = getattr(instance, field.name)
            if old and old != validated_data[field.name]:
                old.delete(save=False)
        return super().update(instance, validated_data)


class PublicFileField(serializers.FileField):
    """File field whose URL respects PUBLIC_URL, like the public API."""

    def to_representation(self, value):
        return absolute(self.context.get("request"), value)


class PublicImageField(serializers.ImageField):
    def to_representation(self, value):
        return absolute(self.context.get("request"), value)


def file_field(**kwargs):
    return PublicFileField(required=False, allow_null=True, **kwargs)


def image_field():
    return PublicImageField(required=False, allow_null=True)


# ---------- Serializers ----------


class SocialLinkAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialLink
        fields = ["id", "label", "url", "order"]


class ProfileAdminSerializer(FileCleanupMixin, serializers.ModelSerializer):
    photo = image_field()
    # Read-only: the CV is uploaded and versioned on the CV page (api/admin/resume.py), so
    # replacing it here can't delete a file the version history still points to.
    cv_file = PublicFileField(read_only=True)

    class Meta:
        model = Profile
        exclude = ["id"]
        read_only_fields = ["updated_at"]


class NameListField(serializers.ListField):
    """A list of names; also accepts the comma/newline text (or JSON text) multipart forms send."""

    def __init__(self, separator=",", **kwargs):
        self.separator = separator
        super().__init__(child=serializers.CharField(allow_blank=True), **kwargs)

    def to_internal_value(self, data):
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = split_lines(data) if self.separator == "\n" else split_commas(data)
        return [item.strip() for item in super().to_internal_value(data) if item.strip()]


class SkillGroupAdminSerializer(serializers.ModelSerializer):
    """The dashboard edits a group as a list of names; ratings live on /skills/ and survive edits here."""

    skills = NameListField(source="skill_list")

    class Meta:
        model = SkillGroup
        fields = ["id", "name", "skills", "order"]

    @transaction.atomic
    def create(self, validated_data):
        names = validated_data.pop("skill_list", [])
        group = super().create(validated_data)
        group.set_skills(names)
        return group

    @transaction.atomic
    def update(self, instance, validated_data):
        names = validated_data.pop("skill_list", None)
        group = super().update(instance, validated_data)
        if names is not None:
            group.set_skills(names)
        return group


class SkillAdminSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="group.name", read_only=True)

    class Meta:
        model = Skill
        fields = ["id", "group", "category", "name", "proficiency", "is_core", "order"]


class AchievementInputSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=500)
    metric = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class ExperienceAdminSerializer(serializers.ModelSerializer):
    """
    `company` is the company's name: a new name creates the company. Dates can be sent as
    start_date / end_date, or as the period text older dashboards send ("Sept 2025 – Present").
    `highlights` (plain lines) and `achievements` ([{text, metric}]) both edit the achievements.
    """

    company = serializers.CharField(source="company.name", max_length=120)
    highlights = NameListField(separator="\n", source="highlight_list", required=False)
    achievements = AchievementInputSerializer(many=True, required=False)
    technologies = JoinedListField(required=False)
    period = serializers.CharField(max_length=60, required=False, allow_blank=True)
    start_precision = serializers.ChoiceField(choices=PRECISIONS, required=False)
    end_precision = serializers.ChoiceField(choices=PRECISIONS, required=False)

    class Meta:
        model = Experience
        fields = [
            "id",
            "role",
            "company",
            "employment_type",
            "location",
            "start_date",
            "start_precision",
            "end_date",
            "end_precision",
            "period",
            "is_current",
            "summary",
            "highlights",
            "achievements",
            "technologies",
            "order",
        ]
        read_only_fields = ["is_current"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["achievements"] = [{"text": a.text, "metric": a.metric} for a in instance.achievements.all()]
        return data

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "The end date can't be before the start date."})
        if end and not start:
            raise serializers.ValidationError({"start_date": "Add a start date too."})
        if self.instance is None and "period" not in attrs and "start_date" not in attrs:
            raise serializers.ValidationError({"start_date": "Add when the role started."})
        return attrs

    @transaction.atomic
    def save(self, **kwargs):
        data = {**self.validated_data, **kwargs}
        company = data.pop("company", None)
        highlights = data.pop("highlight_list", None)
        achievements = data.pop("achievements", None)
        period = data.pop("period", None)
        job = self.instance or Experience()
        for field, value in data.items():
            setattr(job, field, value)
        if company is not None:
            job.company = Company.named(company["name"])
        dates_sent = any(key in self.validated_data for key in ("start_date", "end_date"))
        if period is not None and not dates_sent:
            job.set_period_text(period)
        job.save()
        if achievements is not None:
            job.achievements.all().delete()
            job.achievements.bulk_create(
                job.achievements.model(experience=job, text=a["text"], metric=a.get("metric", ""), order=i)
                for i, a in enumerate(achievements)
            )
        elif highlights is not None:
            job.set_highlights(highlights)
        self.instance = job
        return job


class CompanyAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "slug", "website_url"]
        extra_kwargs = {"slug": {"required": False}}


class ImpactMetricAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImpactMetric
        fields = ["id", "project", "label", "value", "unit", "context", "order"]


class ProjectAdminSerializer(FileCleanupMixin, serializers.ModelSerializer):
    stack = JoinedListField(required=False)
    stack_backend = JoinedListField(required=False)
    stack_frontend = JoinedListField(required=False)
    stack_infra = JoinedListField(required=False)
    stack_data = JoinedListField(required=False)
    cover_image = image_field()
    architecture_diagram = image_field()

    class Meta:
        model = Project
        fields = [
            "id",
            "title",
            "slug",
            "tagline",
            "status",
            "featured",
            "url",
            "repo_url",
            "cover_image",
            "cover_image_alt",
            "architecture_diagram",
            "architecture_alt_text",
            "description",
            "problem",
            "approach",
            "challenges",
            "role",
            "team_size",
            "duration",
            "stack",
            "stack_backend",
            "stack_frontend",
            "stack_infra",
            "stack_data",
            "order",
        ]


class LabAdminSerializer(FileCleanupMixin, serializers.ModelSerializer):
    highlights = JoinedListField(separator="\n", required=False)
    services = JoinedListField(required=False)
    diagram = image_field()

    class Meta:
        model = Lab
        fields = [
            "id",
            "title",
            "slug",
            "category",
            "provider",
            "completed",
            "repo_url",
            "diagram",
            "diagram_alt",
            "summary",
            "highlights",
            "services",
            "order",
        ]


class EducationAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = Education
        fields = ["id", "degree", "institution", "period", "coursework", "order"]


class CertificationAdminSerializer(FileCleanupMixin, serializers.ModelSerializer):
    image = image_field()

    class Meta:
        model = Certification
        fields = ["id", "name", "issuer", "year", "credential_url", "image", "image_alt", "order"]


class TestimonialAdminSerializer(FileCleanupMixin, serializers.ModelSerializer):
    photo = image_field()

    class Meta:
        model = Testimonial
        fields = [
            "id",
            "name",
            "title",
            "company",
            "relationship",
            "quote",
            "photo",
            "photo_alt",
            "linkedin_url",
            "is_published",
            "order",
        ]


class ContactSubjectAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactSubject
        fields = ["id", "label", "is_active", "order"]


class ContactMessageAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactMessage
        fields = ["id", "name", "email", "subject", "message", "is_read", "created_at"]
        read_only_fields = ["name", "email", "subject", "message", "created_at"]
