"""
Content model upgrade, step 3 of 3: drop the old text columns now that 0014 moved their content,
make Experience.company the Company link, and switch on the constraints that need filled-in data.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0014_content_model_data")]

    operations = [
        migrations.RemoveField(model_name="experience", name="company"),
        migrations.RemoveField(model_name="experience", name="highlights"),
        migrations.RenameField(model_name="experience", old_name="company_ref", new_name="company"),
        migrations.AlterField(
            model_name="experience",
            name="company",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="roles", to="portfolio.company"
            ),
        ),
        migrations.RemoveField(model_name="skillgroup", name="skills"),
        migrations.AlterField(
            model_name="lab",
            name="slug",
            field=models.SlugField(
                blank=True,
                help_text="Page address. Made from the title when left empty.",
                max_length=160,
                unique=True,
            ),
        ),
        migrations.AddConstraint(
            model_name="profile",
            constraint=models.CheckConstraint(
                condition=models.Q(("photo", ""), models.Q(("photo_alt", ""), _negated=True), _connector="OR"),
                name="portfolio_profile_photo_has_alt",
            ),
        ),
        migrations.AddConstraint(
            model_name="project",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("cover_image", ""), models.Q(("cover_image_alt", ""), _negated=True), _connector="OR"
                ),
                name="portfolio_project_cover_image_has_alt",
            ),
        ),
        migrations.AddConstraint(
            model_name="project",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("architecture_diagram", ""),
                    models.Q(("architecture_alt_text", ""), _negated=True),
                    _connector="OR",
                ),
                name="portfolio_project_architecture_diagram_has_alt",
            ),
        ),
        migrations.AddConstraint(
            model_name="lab",
            constraint=models.CheckConstraint(
                condition=models.Q(("diagram", ""), models.Q(("diagram_alt", ""), _negated=True), _connector="OR"),
                name="portfolio_lab_diagram_has_alt",
            ),
        ),
        migrations.AddConstraint(
            model_name="certification",
            constraint=models.CheckConstraint(
                condition=models.Q(("image", ""), models.Q(("image_alt", ""), _negated=True), _connector="OR"),
                name="portfolio_certification_image_has_alt",
            ),
        ),
        migrations.AddConstraint(
            model_name="testimonial",
            constraint=models.CheckConstraint(
                condition=models.Q(("photo", ""), models.Q(("photo_alt", ""), _negated=True), _connector="OR"),
                name="portfolio_testimonial_photo_has_alt",
            ),
        ),
    ]
