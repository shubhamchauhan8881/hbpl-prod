import exams.storage
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("exams", "0026_examapplication_admit_card_generation_last_error")]

    operations = [
        migrations.AlterField(
            model_name="examapplication",
            name="admit_card_file",
            field=models.FileField(
                blank=True,
                null=True,
                storage=exams.storage.private_admit_card_storage,
                upload_to="exam/admit-cards/%Y/%m/",
            ),
        ),
    ]
