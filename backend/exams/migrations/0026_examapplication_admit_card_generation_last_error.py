from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("exams", "0025_studentprofile_encrypted_aadhaar_number")]

    operations = [
        migrations.AddField(
            model_name="examapplication",
            name="admit_card_generation_last_error",
            field=models.TextField(blank=True),
        ),
    ]
