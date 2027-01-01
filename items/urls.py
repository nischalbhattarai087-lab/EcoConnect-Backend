from rest_framework.routers import DefaultRouter

from .views import CategoryViewSet, ItemViewSet

router = DefaultRouter()
router.register('items', ItemViewSet)
router.register('categories', CategoryViewSet)
urlpatterns = router.urls
