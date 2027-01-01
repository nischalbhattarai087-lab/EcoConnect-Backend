from rest_framework.routers import DefaultRouter

from .views import CategoryViewSet, ItemRequestViewSet, ItemViewSet

router = DefaultRouter()
router.register('items', ItemViewSet)
router.register('categories', CategoryViewSet)
router.register('requests', ItemRequestViewSet, basename='request')
urlpatterns = router.urls
