from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('projects', '0003_project_contract_row_alter_project_service'),
    ]

    operations = [
        migrations.AlterField(
            model_name='project',
            name='scale',
            field=models.CharField(
                blank=True,
                help_text='مثلاً ۴۰۰۰ هکتار یا ۱۴۴ کیلومتر',
                max_length=80,
                verbose_name='مقیاس / مساحت پروژه',
            ),
        ),
    ]
