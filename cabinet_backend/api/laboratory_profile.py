"""Read without creating defaults; manager-only tenant identity updates."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from customers.models import Client
from .models import LaboratoryProfile
from .permissions import TenantMemberPermission, actor_role
from .case_serializers import actor_identity


class LaboratoryProfilePermission(TenantMemberPermission):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return actor_role(request) in ({'MANAGER', 'COMPTABILITE'} if request.method in {'GET', 'HEAD', 'OPTIONS'} else {'MANAGER'})


class LaboratoryProfileSerializer(serializers.ModelSerializer):
    has_stamp = serializers.SerializerMethodField()

    def get_has_stamp(self, profile):
        return bool(profile.stamp_storage_name)

    class Meta:
        model = LaboratoryProfile
        fields = ['id', 'legal_name', 'address', 'city', 'phone', 'email', 'ice',
                  'identifiant_fiscal', 'registre_commerce', 'patente', 'has_stamp', 'updated_at', 'updated_by']
        read_only_fields = ['id', 'updated_at', 'updated_by']
        extra_kwargs = {'ice': {'trim_whitespace': False}}


@api_view(['GET', 'PUT'])
@permission_classes([LaboratoryProfilePermission])
def laboratory_profile(request):
    if request.method == 'PUT':
        with transaction.atomic():
            # Lock the owning tenant even before the singleton exists, serializing first creation.
            Client.objects.select_for_update().get(pk=request.tenant.pk)
            profile = LaboratoryProfile.objects.filter(pk=1).first()
            serializer = LaboratoryProfileSerializer(profile, data=request.data)
            serializer.is_valid(raise_exception=True)
            profile = serializer.save(updated_by=actor_identity(request))
    else:
        profile = LaboratoryProfile.objects.filter(pk=1).first() or LaboratoryProfile()
    response = Response(LaboratoryProfileSerializer(profile).data)
    response['Cache-Control'] = 'no-store'
    return response


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([LaboratoryProfilePermission])
def laboratory_stamp(request):
    """Lab stamp/signature image: private file, manager-only changes, printed on newly generated documents."""
    from .documents import clean_stamp_image, private_open, save_bytes, storage
    if request.method == 'GET':
        profile = LaboratoryProfile.objects.filter(pk=1).first()
        if profile is None or not profile.stamp_storage_name:
            return Response({'detail': 'No stamp uploaded.'}, status=404)
        with private_open(profile.stamp_storage_name) as handle:
            response = HttpResponse(handle.read(), content_type='image/png')
        response['Cache-Control'] = 'no-store'
        return response
    content = None
    if request.method == 'PUT':
        try:
            content = clean_stamp_image(request.FILES.get('file'))
        except ValidationError as exc:
            return Response({'file': exc.messages}, status=400)
    with transaction.atomic():
        Client.objects.select_for_update().get(pk=request.tenant.pk)
        profile = LaboratoryProfile.objects.filter(pk=1).first() or LaboratoryProfile()
        previous = profile.stamp_storage_name
        if content is None and not previous:
            return Response(LaboratoryProfileSerializer(profile).data, headers={'Cache-Control': 'no-store'})
        profile.stamp_storage_name = save_bytes('laboratory', 'stamp.png', content)[0] if content else ''
        profile.updated_by = actor_identity(request)
        profile.save()
        if previous:
            transaction.on_commit(lambda: storage().delete(previous))
    response = Response(LaboratoryProfileSerializer(profile).data)
    response['Cache-Control'] = 'no-store'
    return response
