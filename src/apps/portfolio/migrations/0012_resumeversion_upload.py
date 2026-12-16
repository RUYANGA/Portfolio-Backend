from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portfolio", "0011_adminmutationreceipt"),
    ]

    operations = [
        migrations.AddField(
            model_name="resumeversion",
            name="source",
            field=models.CharField(
                choices=[("builder", "Built in the dashboard"), ("upload", "Uploaded PDF")],
                default="builder",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="resumeversion",
            name="original_name",
            field=models.CharField(blank=True, help_text="File name on the uploader's computer.", max_length=255),
        ),
        migrations.AddField(
            model_name="resumeversion",
            name="size",
            field=models.PositiveIntegerField(blank=True, help_text="File size in bytes.", null=True),
        ),
        migrations.AlterField(
            model_name="resumeversion",
            name="content",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
