from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('financiacion_educativa', '0038_convenio_reparto_intereses')]
    operations = [
        migrations.AddField(
            model_name='conveniorepartointereseducativo',
            name='recuperar_valor_programa',
            field=models.BooleanField(
                default=False, verbose_name='Recuperar el valor original del programa con el capital aplicado',
            ),
        ),
    ]
