from django.db import migrations
from django.utils import timezone

BODY = '<section id="agreement"><h2>Согласование заказа</h2><p>Выберите модель или расскажите об идее подарка. Обсудим размер, параметры металла и камней, пожелания к исполнению, стоимость, сроки и получение. Заявка начинает обсуждение, но сама по себе не является оформленным заказом.</p><p>Все изделия предлагаются по индивидуальному расчёту. Стоимость выбранного исполнения уточняется после обсуждения параметров и согласуется до заказа.</p></section>\n<section id="payment"><h2>Оплата</h2><p>На сайте нет онлайн-оплаты. Способ оплаты, порядок внесения платежей и условия расчётов <strong>уточняются при согласовании заказа</strong>. До оплаты уточните состав заказа и его окончательную стоимость.</p></section>\n<section id="delivery"><h2>Изготовление и получение</h2><p>Срок изготовления уточняется для выбранной модели и исполнения. Способы получения, география, стоимость доставки и возможность личной передачи <strong>уточняются</strong>. Обсудите желаемую дату подарка заранее — она учитывается как пожелание.</p></section>\n<section id="warranty"><h2>Гарантия и сопровождение</h2><p>Срок гарантии, условия обслуживания и порядок обращения <strong>уточняются</strong>. Запросите условия, относящиеся к выбранному изделию, при согласовании заказа.</p><p>Если возник вопрос по изделию, напишите на <a href="mailto:davakov75@gmail.com">davakov75@gmail.com</a>. Укажите модель, опишите ситуацию и при необходимости приложите фотографии.</p></section>\n<section id="changes"><h2>Изменение и отмена заказа</h2><p>Возможность изменения параметров, отмены и порядок расчётов <strong>уточняются до оформления заказа</strong>. Если вы хотите изменить согласованное исполнение, свяжитесь с нами и укажите, какие детали требуется пересмотреть.</p></section>\n<section><h2>Документы изделия</h2><p>Характеристики, сведения о камнях и наличие сопровождающих документов уточняются по конкретной модели. <a href="/documents/#product-documents">О сертификатах и документах</a>.</p></section>\n'

def seed(apps,schema_editor):
    Document=apps.get_model('shop','TermsDocument')
    Revision=apps.get_model('shop','TermsRevision')
    Change=apps.get_model('shop','TermsChange')
    Event=apps.get_model('shop','InquiryEvent')
    Document.objects.get_or_create(code='order',defaults={'title':'Условия заказа'})
    revision=Revision.objects.create(document_id='order',number=1,title='Оплата, доставка и гарантия',body=BODY,
        effective_at=timezone.now(),published=True,published_at=timezone.now())
    Change.objects.create(revision=revision,action='published',title=revision.title,body=revision.body,effective_at=revision.effective_at)
    Event.objects.filter(notification_sent=True).update(email_status='sent')

class Migration(migrations.Migration):
    dependencies=[('shop','0005_termsdocument_accesslink_email_error_and_more')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
