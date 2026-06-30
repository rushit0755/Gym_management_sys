from . import models
def get_logo(request):
    logo = models.AppSetting.objects.first()
    return {
        'logo': logo
    }