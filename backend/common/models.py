from django.db import models


class DemoRecord(models.Model):
    demo_key = models.CharField(max_length=100, unique=True, null=True, editable=False)

    class Meta:
        abstract = True
