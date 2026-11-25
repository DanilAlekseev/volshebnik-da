from django.db import migrations

def seed(apps,schema_editor):
    Material=apps.get_model('shop','EditorialMaterial')
    Product=apps.get_model('shop','Product')
    product=Product.objects.filter(uid='921477712992').first()
    Material.objects.get_or_create(kind='personalization',title='Шаблон: одна модель — два исполнения',defaults={
        'product':product,'body':'Замените этот черновик подтверждённым примером. Укажите два доступных исполнения одной модели, подпишите отличия, ограничения размера и надписи, влияние на расчёт. Загрузите сопоставимые фотографии. Отметьте подтверждение фактов и прав только после проверки владельцем.'})
    Material.objects.get_or_create(kind='story',title='Шаблон: история подарка',defaults={
        'body':'Для реальной истории: человек и повод → замысел → выбранная модель → личная деталь → согласование → результат. Добавьте разрешённое фото и ссылку на модель. Нужны разрешение участника истории и подтверждение фактов. Не публикуйте этот шаблон как отзыв клиента.'})
    Material.objects.get_or_create(kind='production',title='Шаблон: как создаётся украшение',defaults={
        'body':'Заполните подтверждёнными фактами: участники процесса и их роль, проверка параметров, этап изготовления, согласование и передача. Нужны разрешённые фотографии и достоверные сведения об исполнителях. Не обещайте сроки и условия без утверждения владельца.'})

class Migration(migrations.Migration):
    dependencies=[('shop','0003_public_catalog_and_legacy_states')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
