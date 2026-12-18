"""
Roll back the content model upgrade (0013-0015), step 1 of 3: bring back the original columns.

The rollback moves forward instead of unapplying 0013-0015, because 0015 dropped columns whose
content now lives in the new tables. Here the original columns come back empty; 0017 copies the
content into them and 0018 removes the upgrade's tables and columns.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0015_content_model_cleanup")]

    operations = [
        migrations.RenameField(model_name="experience", old_name="company", new_name="company_ref"),
        migrations.AddField(
            model_name="experience",
            name="company",
            field=models.CharField(default="", max_length=120),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="experience",
            name="highlights",
            field=models.TextField(blank=True, help_text="One achievement per line."),
        ),
        migrations.AddField(
            model_name="skillgroup",
            name="skills",
            field=models.TextField(default="", help_text="Comma-separated, e.g. Python, Django, FastAPI"),
            preserve_default=False,
        ),
    ]
