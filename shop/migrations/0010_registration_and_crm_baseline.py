from django.db import migrations
from django.utils import timezone


def forward(apps,schema_editor):
    Client=apps.get_model('shop','ClientAccount');Member=apps.get_model('shop','Membership');Link=apps.get_model('shop','AccessLink')
    Inquiry=apps.get_model('shop','Inquiry');Job=apps.get_model('shop','CRMJob')
    now=timezone.now()
    for client in Client.objects.filter(verified_at__isnull=False).iterator():
        first=Link.objects.filter(client_id=client.pk,used_at__isnull=False).order_by('used_at').values_list('used_at',flat=True).first()
        client.registered_at=first
        client.registration_source='migrated_used_email_link' if first else 'migrated_verified_date_unknown'
        client.registration_migrated_at=now
        client.save(update_fields=['registered_at','registration_source','registration_migrated_at'])
        member,created=Member.objects.get_or_create(client_id=client.pk,defaults={'registration_at':first,'source':client.registration_source})
        if not created:
            member.registration_at=first
            member.source=client.registration_source
            member.save(update_fields=['registration_at','source'])
    for inquiry in Inquiry.objects.iterator():Job.objects.get_or_create(inquiry_id=inquiry.pk,defaults={'state':'blocked','error_code':'account_not_verified'})

class Migration(migrations.Migration):
    dependencies=[('shop','0009_manufacturer_productioncalendar_and_more')]
    operations=[migrations.RunPython(forward,migrations.RunPython.noop)]
