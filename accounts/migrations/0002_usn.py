from django.db import migrations, models


class Migration(migrations.Migration):
    """Students are identified by their college USN (University Seat Number)."""

    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.RenameField(model_name="studentprofile", old_name="student_id", new_name="usn"),
        migrations.AlterField(
            model_name="studentprofile",
            name="usn",
            field=models.CharField("USN", max_length=20, unique=True, help_text="University Seat Number, e.g. NN25MCA020"),
        ),
    ]
