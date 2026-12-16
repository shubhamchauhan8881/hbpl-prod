from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("exams", "0034_exam_ranking_scope_examprize")]

    operations = [
        migrations.AddField(
            model_name="examquestionpaper",
            name="pdf_cache",
            field=models.JSONField(blank=True, default=dict, editable=False),
        ),
    ]
