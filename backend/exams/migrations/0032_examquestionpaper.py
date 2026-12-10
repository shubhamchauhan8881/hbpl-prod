from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("exams", "0031_examseatingplan"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExamQuestionPaper",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("class_name", models.CharField(max_length=20)),
                ("version", models.PositiveIntegerField(default=1)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("finalized", "Finalized")], default="draft", max_length=12)),
                ("paper_code", models.CharField(blank=True, max_length=60)),
                ("duration_minutes", models.PositiveIntegerField(default=90)),
                ("instructions", models.TextField(blank=True)),
                ("sections", models.JSONField(blank=True, default=list)),
                ("marks_per_question", models.DecimalField(decimal_places=2, default=2, max_digits=6)),
                ("negative_marking", models.DecimalField(decimal_places=2, default=0, max_digits=6)),
                ("questions", models.JSONField(blank=True, default=list)),
                ("finalized_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_question_papers", to=settings.AUTH_USER_MODEL)),
                ("finalized_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="finalized_question_papers", to=settings.AUTH_USER_MODEL)),
                ("exam", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="question_papers", to="exams.exam")),
            ],
            options={"ordering": ["exam_id", "class_name", "-version"]},
        ),
        migrations.AddConstraint(
            model_name="examquestionpaper",
            constraint=models.UniqueConstraint(fields=("exam", "class_name", "version"), name="unique_exam_class_paper_version"),
        ),
    ]
