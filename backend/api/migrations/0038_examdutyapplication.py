import core.storage
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0037_alter_volunteerapplication_applicant"),
        ("exams", "0036_examapplication_roll_number"),
    ]

    operations = [
        migrations.CreateModel(
            name="ExamDutyApplication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("duty_id", models.CharField(blank=True, max_length=32, null=True, unique=True)),
                ("status", models.CharField(choices=[("submitted", "Submitted"), ("issued", "ID card issued")], default="submitted", max_length=12)),
                ("full_name", models.CharField(max_length=200)),
                ("email", models.EmailField(max_length=254)),
                ("mobile", models.CharField(max_length=20)),
                ("institution", models.CharField(max_length=200)),
                ("designation", models.CharField(max_length=120)),
                ("qualification", models.CharField(max_length=160)),
                ("experience_years", models.PositiveSmallIntegerField(default=0)),
                ("district", models.CharField(max_length=120)),
                ("state", models.CharField(max_length=120)),
                ("duty_role", models.CharField(choices=[("invigilator", "Invigilator"), ("centre_supervisor", "Centre supervisor"), ("exam_support", "Examination support")], max_length=30)),
                ("assigned_school_name", models.CharField(blank=True, max_length=300)),
                ("room_number", models.CharField(blank=True, max_length=80)),
                ("assigned_centre_address", models.TextField(blank=True)),
                ("issued_at", models.DateTimeField(blank=True, null=True)),
                ("photo", models.ImageField(storage=core.storage.PrivateMediaStorage(), upload_to="exam-duty/photos/%Y/%m/")),
                ("signature", models.ImageField(storage=core.storage.PrivateMediaStorage(), upload_to="exam-duty/signatures/%Y/%m/")),
                ("id_card", models.FileField(blank=True, storage=core.storage.PrivateMediaStorage(), upload_to="exam-duty/id-cards/%Y/%m/")),
                ("email_status", models.CharField(choices=[("pending", "Pending"), ("sent", "Sent"), ("failed", "Failed")], default="pending", max_length=12)),
                ("email_error", models.CharField(blank=True, max_length=300)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("exam", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="duty_applications", to="exams.exam")),
                ("assigned_centre", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="duty_staff", to="exams.examcentre")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
