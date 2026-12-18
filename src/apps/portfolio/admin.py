from django.contrib import admin
from django.utils.html import format_html

from apps.portfolio.models import (
    Achievement,
    Certification,
    Company,
    ContactMessage,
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
)

admin.site.site_header = "Portfolio admin"
admin.site.site_title = "Portfolio admin"
admin.site.index_title = "Site content"


def preview(file, height=60):
    """Small thumbnail for image fields in lists and forms."""
    if not file:
        return "—"
    return format_html(
        '<img src="{}" style="height:{}px;border-radius:6px;border:1px solid #ddd;object-fit:cover">',
        file.url,
        height,
    )


class SocialLinkInline(admin.TabularInline):
    model = SocialLink
    extra = 0
    fields = ["label", "url", "order"]


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    inlines = [SocialLinkInline]
    list_display = ["name", "title", "available_for_work", "updated_at"]
    readonly_fields = ["photo_preview", "updated_at"]
    fieldsets = [
        ("Identity", {"fields": ["name", "title", "headline", "location", "email", "phone"]}),
        ("About", {"fields": ["summary", "about", "years_experience"]}),
        ("Files", {"fields": ["photo", "photo_alt", "photo_preview", "cv_file"]}),
        ("Availability", {"fields": ["available_for_work", "availability_text"]}),
        (
            "Section headings and intros",
            {
                "description": "Wording shown around each section of the site.",
                "fields": [
                    "about_heading",
                    "experience_intro",
                    "projects_intro",
                    "skills_intro",
                    "contact_heading",
                    "contact_intro",
                ],
            },
        ),
        ("Search engines", {"fields": ["meta_description"]}),
        (None, {"fields": ["updated_at"]}),
    ]

    @admin.display(description="Current photo")
    def photo_preview(self, obj):
        return preview(obj.photo, 120)

    def has_add_permission(self, request):
        return not Profile.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class SkillInline(admin.TabularInline):
    model = Skill
    extra = 0
    fields = ["name", "proficiency", "is_core", "order"]


@admin.register(SkillGroup)
class SkillGroupAdmin(admin.ModelAdmin):
    inlines = [SkillInline]
    list_display = ["name", "order"]
    list_editable = ["order"]
    search_fields = ["name", "items__name"]


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "website_url"]
    prepopulated_fields = {"slug": ["name"]}
    search_fields = ["name"]


class AchievementInline(admin.TabularInline):
    model = Achievement
    extra = 0
    fields = ["text", "metric", "order"]


@admin.register(Experience)
class ExperienceAdmin(admin.ModelAdmin):
    inlines = [AchievementInline]
    list_display = ["role", "company", "employment_type", "period", "is_current", "order"]
    list_editable = ["order"]
    list_filter = ["employment_type", "is_current", "company"]
    list_select_related = ["company"]
    search_fields = ["role", "company__name", "technologies"]
    readonly_fields = ["period", "is_current"]
    fieldsets = [
        (None, {"fields": ["role", "company", "employment_type", "location", "order"]}),
        (
            "Dates",
            {"fields": [("start_date", "start_precision"), ("end_date", "end_precision"), "period", "is_current"]},
        ),
        ("Details", {"fields": ["summary", "technologies"]}),
    ]


class ImpactMetricInline(admin.TabularInline):
    model = ImpactMetric
    extra = 0
    fields = ["label", "value", "unit", "context", "order"]


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    inlines = [ImpactMetricInline]
    list_display = ["thumbnail", "title", "status", "featured", "order"]
    list_display_links = ["thumbnail", "title"]
    list_editable = ["status", "featured", "order"]
    list_filter = ["status", "featured"]
    prepopulated_fields = {"slug": ["title"]}
    search_fields = ["title", "tagline", "description", "stack"]
    readonly_fields = ["cover_preview"]
    fieldsets = [
        (None, {"fields": ["title", "slug", "tagline", "status", "featured", "order"]}),
        ("Links", {"fields": ["url", "repo_url"]}),
        (
            "Images",
            {
                "fields": [
                    "cover_image",
                    "cover_image_alt",
                    "cover_preview",
                    "architecture_diagram",
                    "architecture_alt_text",
                ]
            },
        ),
        (
            "Case study",
            {"fields": ["description", "problem", "approach", "challenges", "role", "team_size", "duration"]},
        ),
        ("Tech stack", {"fields": ["stack", "stack_backend", "stack_frontend", "stack_infra", "stack_data"]}),
    ]

    @admin.display(description="")
    def thumbnail(self, obj):
        return preview(obj.cover_image, 40)

    @admin.display(description="Current cover")
    def cover_preview(self, obj):
        return preview(obj.cover_image, 180)


@admin.register(Lab)
class LabAdmin(admin.ModelAdmin):
    list_display = ["thumbnail", "title", "category", "provider", "completed", "order"]
    list_display_links = ["thumbnail", "title"]
    list_editable = ["order"]
    list_filter = ["provider", "category"]
    search_fields = ["title", "summary", "services"]
    readonly_fields = ["diagram_preview"]
    fieldsets = [
        (None, {"fields": ["title", "slug", "category", "provider", "completed", "repo_url", "order"]}),
        ("Architecture diagram", {"fields": ["diagram", "diagram_alt", "diagram_preview"]}),
        ("Details", {"fields": ["summary", "highlights", "services"]}),
    ]

    @admin.display(description="")
    def thumbnail(self, obj):
        return preview(obj.diagram, 40)

    @admin.display(description="Current diagram")
    def diagram_preview(self, obj):
        return preview(obj.diagram, 180)


@admin.register(Education)
class EducationAdmin(admin.ModelAdmin):
    list_display = ["degree", "institution", "period", "order"]
    list_editable = ["order"]


@admin.register(Certification)
class CertificationAdmin(admin.ModelAdmin):
    list_display = ["thumbnail", "name", "issuer", "year", "order"]
    list_display_links = ["thumbnail", "name"]
    list_editable = ["order"]
    list_filter = ["issuer", "year"]
    search_fields = ["name", "issuer"]
    readonly_fields = ["image_preview"]
    fields = ["name", "issuer", "year", "credential_url", "image", "image_alt", "image_preview", "order"]

    @admin.display(description="")
    def thumbnail(self, obj):
        return preview(obj.image, 40)

    @admin.display(description="Current image")
    def image_preview(self, obj):
        return preview(obj.image, 180)


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ["name", "title", "company", "is_published", "order"]
    list_editable = ["is_published", "order"]
    list_filter = ["is_published"]
    search_fields = ["name", "company", "quote"]


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ["name", "email", "subject", "created_at", "is_read"]
    list_filter = ["is_read", "created_at"]
    list_editable = ["is_read"]
    readonly_fields = ["name", "email", "subject", "message", "created_at"]
    search_fields = ["name", "email", "subject", "message"]
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False
