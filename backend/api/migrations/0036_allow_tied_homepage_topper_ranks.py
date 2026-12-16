from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0035_volunteer_enquiry"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="homepagetopper",
            name="unique_homepage_topper_year_rank",
        ),
    ]
