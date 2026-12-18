"""
Roll back the content model upgrade, step 3 of 3: remove its tables, columns, indexes and
constraints, and give the remaining fields their original definitions. After this the schema is
exactly what it was at 0012.
"""

from django.db import migrations, models

ORDER = models.PositiveIntegerField(default=0, help_text="Lower numbers appear first.")


def order_field(model_name):
    return migrations.AlterField(model_name=model_name, name="order", field=ORDER.clone())


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0017_rollback_content_model_data")]

    operations = [
        # Constraints and indexes
        migrations.RemoveConstraint(model_name="experience", name="portfolio_experience_ends_after_start"),
        migrations.RemoveConstraint(model_name="skill", name="portfolio_skill_unique_in_group"),
        migrations.RemoveConstraint(model_name="profile", name="portfolio_profile_photo_has_alt"),
        migrations.RemoveConstraint(model_name="project", name="portfolio_project_cover_image_has_alt"),
        migrations.RemoveConstraint(model_name="project", name="portfolio_project_architecture_diagram_has_alt"),
        migrations.RemoveConstraint(model_name="lab", name="portfolio_lab_diagram_has_alt"),
        migrations.RemoveConstraint(model_name="certification", name="portfolio_certification_image_has_alt"),
        migrations.RemoveConstraint(model_name="testimonial", name="portfolio_testimonial_photo_has_alt"),
        migrations.RemoveIndex(model_name="project", name="portfolio_project_featured_idx"),
        migrations.RemoveIndex(model_name="testimonial", name="portfolio_testimonial_pub_idx"),
        # Experience
        migrations.RemoveField(model_name="experience", name="company_ref"),
        migrations.RemoveField(model_name="experience", name="employment_type"),
        migrations.RemoveField(model_name="experience", name="start_date"),
        migrations.RemoveField(model_name="experience", name="start_precision"),
        migrations.RemoveField(model_name="experience", name="end_date"),
        migrations.RemoveField(model_name="experience", name="end_precision"),
        migrations.AlterField(
            model_name="experience",
            name="period",
            field=models.CharField(help_text="As it should appear, e.g. 2023 – Present", max_length=60),
        ),
        migrations.AlterField(model_name="experience", name="is_current", field=models.BooleanField(default=False)),
        # New tables
        migrations.DeleteModel(name="Achievement"),
        migrations.DeleteModel(name="ImpactMetric"),
        migrations.DeleteModel(name="Skill"),
        migrations.DeleteModel(name="Testimonial"),
        migrations.DeleteModel(name="Company"),
        # Project
        migrations.RemoveField(model_name="project", name="architecture_alt_text"),
        migrations.RemoveField(model_name="project", name="architecture_diagram"),
        migrations.RemoveField(model_name="project", name="architecture_height"),
        migrations.RemoveField(model_name="project", name="architecture_width"),
        migrations.RemoveField(model_name="project", name="challenges"),
        migrations.RemoveField(model_name="project", name="cover_image_alt"),
        migrations.RemoveField(model_name="project", name="cover_image_height"),
        migrations.RemoveField(model_name="project", name="cover_image_width"),
        migrations.RemoveField(model_name="project", name="duration"),
        migrations.RemoveField(model_name="project", name="role"),
        migrations.RemoveField(model_name="project", name="stack_backend"),
        migrations.RemoveField(model_name="project", name="stack_data"),
        migrations.RemoveField(model_name="project", name="stack_frontend"),
        migrations.RemoveField(model_name="project", name="stack_infra"),
        migrations.RemoveField(model_name="project", name="team_size"),
        migrations.AlterField(
            model_name="project",
            name="problem",
            field=models.TextField(blank=True, help_text="What problem did it solve? Shown on the project page."),
        ),
        migrations.AlterField(
            model_name="project",
            name="approach",
            field=models.TextField(blank=True, help_text="How you built it and your contribution."),
        ),
        migrations.AlterField(
            model_name="project", name="cover_image", field=models.ImageField(blank=True, upload_to="projects/")
        ),
        migrations.AlterField(
            model_name="project",
            name="stack",
            field=models.CharField(blank=True, help_text="Comma-separated.", max_length=300),
        ),
        migrations.AlterField(
            model_name="project",
            name="featured",
            field=models.BooleanField(default=False, help_text="Featured projects get a full case study."),
        ),
        # Lab
        migrations.RemoveField(model_name="lab", name="diagram_alt"),
        migrations.RemoveField(model_name="lab", name="diagram_height"),
        migrations.RemoveField(model_name="lab", name="diagram_width"),
        migrations.RemoveField(model_name="lab", name="slug"),
        migrations.AlterField(
            model_name="lab",
            name="diagram",
            field=models.ImageField(
                blank=True, help_text="Architecture diagram, shown on the card.", upload_to="labs/"
            ),
        ),
        # Profile
        migrations.RemoveField(model_name="profile", name="photo_alt"),
        migrations.RemoveField(model_name="profile", name="photo_height"),
        migrations.RemoveField(model_name="profile", name="photo_width"),
        migrations.AlterField(
            model_name="profile", name="photo", field=models.ImageField(blank=True, upload_to="profile/")
        ),
        # Certification
        migrations.RemoveField(model_name="certification", name="image_alt"),
        migrations.RemoveField(model_name="certification", name="image_height"),
        migrations.RemoveField(model_name="certification", name="image_width"),
        migrations.AlterField(
            model_name="certification",
            name="image",
            field=models.ImageField(
                blank=True, help_text="Picture of the certificate, shown on the site.", upload_to="certificates/"
            ),
        ),
        # Display order: no index, as before
        *[
            order_field(name)
            for name in (
                "certification",
                "contactsubject",
                "education",
                "experience",
                "lab",
                "project",
                "skillgroup",
                "sociallink",
            )
        ],
    ]
