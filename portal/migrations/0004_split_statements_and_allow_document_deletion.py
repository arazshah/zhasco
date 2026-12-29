from django.db import migrations, models
import django.db.models.deletion


def archive_ambiguous_statements(apps, schema_editor):
    Document = apps.get_model('portal', 'Document')
    Document.objects.using(schema_editor.connection.alias).filter(category='statement').update(category='legacy_statement')


def restore_ambiguous_statements(apps, schema_editor):
    Document = apps.get_model('portal', 'Document')
    Document.objects.using(schema_editor.connection.alias).filter(category='legacy_statement').update(category='statement')


class Migration(migrations.Migration):
    dependencies = [
        ('portal', '0003_alter_revision_options_alter_document_category_and_more'),
    ]

    operations = [
        migrations.RunPython(archive_ambiguous_statements, restore_ambiguous_statements),
        migrations.AlterField(
            model_name='document',
            name='category',
            field=models.CharField(
                choices=[
                    ('contract', 'قرارداد'), ('guarantee', 'تضامین'),
                    ('statement_consultant', 'صورت‌وضعیت مشاور'),
                    ('statement_contractor', 'صورت‌وضعیت پیمانکار'),
                    ('minutes', 'صورت‌جلسات'), ('incoming', 'مکاتبات ورودی'),
                    ('outgoing', 'مکاتبات خروجی'), ('letter', 'مکاتبات (آرشیو قبلی)'),
                    ('other', 'صورت‌جلسات و سایر مدارک (آرشیو قبلی)'),
                    ('legacy_contract', 'قرارداد و تضامین (آرشیو قبلی)'),
                    ('legacy_statement', 'صورت‌وضعیت‌ها (آرشیو قبلی)'),
                ], max_length=20, verbose_name='دسته',
            ),
        ),
        migrations.AlterField(
            model_name='revision', name='document',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='revisions', to='portal.document', verbose_name='پرونده'),
        ),
        migrations.AlterField(
            model_name='attachment', name='revision',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attachments', to='portal.revision'),
        ),
        migrations.AlterField(
            model_name='accesslog', name='attachment',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='portal.attachment'),
        ),
    ]
