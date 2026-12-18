from django.apps import AppConfig


class PortfolioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.portfolio"
    # Label kept as "portfolio" so existing tables and migrations stay valid.
    label = "portfolio"
    verbose_name = "Portfolio"

    def ready(self):
        from apps.caching import Tag, track

        from . import models

        # Everything shown on the public site. ContactMessage, Resume drafts and receipts are not.
        for model in (
            models.Profile,
            models.SocialLink,
            models.SkillGroup,
            models.Skill,
            models.Company,
            models.Experience,
            models.Achievement,
            models.Project,
            models.ImpactMetric,
            models.Testimonial,
            models.Lab,
            models.Education,
            models.Certification,
            models.ContactSubject,
        ):
            track(model, Tag.PORTFOLIO)
