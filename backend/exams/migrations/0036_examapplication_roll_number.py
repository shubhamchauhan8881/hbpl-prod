from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("exams", "0035_examquestionpaper_pdf_cache"),
    ]

    operations = [
        migrations.AddField(
            model_name="examapplication",
            name="roll_number",
            field=models.CharField(blank=True, max_length=80, null=True, unique=True),
        ),
    ]
