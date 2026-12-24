from rest_framework import serializers
from django.conf import settings
from django.db import transaction as db_transaction
from account.models import SupplierProfile
from .models import (
    ItineraryBoard,
    ItineraryColumn,
    ItineraryCard,
    ItineraryCardAttachment,
    ItineraryCardChecklist,
    ItineraryTransaction,
    ItineraryTransactionStatus,
)


class ItineraryTransactionPaymentUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating payment information on itinerary transactions."""
    
    class Meta:
        model = ItineraryTransaction
        fields = [
            'payment_amount',
            'payment_transfer_date',
            'payment_proof_image',
        ]
    
    def update(self, instance, validated_data):
        """Update payment information and set payment status to PENDING."""
        instance.payment_amount = validated_data.get('payment_amount', instance.payment_amount)
        instance.payment_transfer_date = validated_data.get('payment_transfer_date', instance.payment_transfer_date)
        
        # Handle image upload
        if 'payment_proof_image' in validated_data:
            instance.payment_proof_image = validated_data['payment_proof_image']
        
        # Set payment status to PENDING when payment is uploaded
        instance.payment_status = 'PENDING'
        instance.save()
        
        return instance


class ItineraryCardChecklistSerializer(serializers.ModelSerializer):
    """Serializer for card checklists."""
    
    items_count = serializers.SerializerMethodField()
    completed_count = serializers.SerializerMethodField()
    
    def get_items_count(self, obj):
        return len(obj.items) if obj.items else 0
    
    def get_completed_count(self, obj):
        if not obj.items:
            return 0
        return sum(1 for item in obj.items if item.get('completed', False))
    
    class Meta:
        model = ItineraryCardChecklist
        fields = [
            'id',
            'card',
            'title',
            'items',
            'items_count',
            'completed_count',
            'order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ItineraryCardAttachmentSerializer(serializers.ModelSerializer):
    """Serializer for card attachments."""
    
    file_url = serializers.SerializerMethodField()
    
    def get_file_url(self, obj):
        """Get full URL for the attachment file."""
        if obj.file:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.file.url)
            return obj.file.url
        return None
    
    class Meta:
        model = ItineraryCardAttachment
        fields = [
            'id',
            'card',
            'file',
            'file_url',
            'name',
            'file_type',
            'file_size',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']


class ItineraryCardSerializer(serializers.ModelSerializer):
    """Serializer for itinerary cards."""
    
    cover_image_url = serializers.SerializerMethodField()
    attachments = ItineraryCardAttachmentSerializer(many=True, read_only=True)
    checklists = ItineraryCardChecklistSerializer(many=True, read_only=True)
    created_by_email = serializers.EmailField(source='created_by.email', read_only=True, allow_null=True)
    
    def get_cover_image_url(self, obj):
        """Get full URL for the cover image."""
        if obj.cover_image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.cover_image.url)
            return obj.cover_image.url
        return None
    
    class Meta:
        model = ItineraryCard
        fields = [
            'id',
            'column',
            'title',
            'description',
            'start_time',
            'end_time',
            'date',
            'location_name',
            'location_address',
            'latitude',
            'longitude',
            'cover_image',
            'cover_image_url',
            'order',
            'created_by',
            'created_by_email',
            'created_at',
            'updated_at',
            'attachments',
            'checklists',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ItineraryColumnSerializer(serializers.ModelSerializer):
    """Serializer for itinerary columns."""
    
    cards = ItineraryCardSerializer(many=True, read_only=True)
    cards_count = serializers.IntegerField(source='cards.count', read_only=True)
    
    class Meta:
        model = ItineraryColumn
        fields = [
            'id',
            'board',
            'title',
            'description',
            'order',
            'created_at',
            'updated_at',
            'cards',
            'cards_count',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ItineraryBoardListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for board list views."""
    
    supplier_name = serializers.CharField(source='effective_supplier_name', read_only=True)
    columns_count = serializers.IntegerField(source='columns.count', read_only=True)
    package_image_url = serializers.SerializerMethodField()
    
    class Meta:
        model = ItineraryBoard
        fields = [
            'id',
            'title',
            'slug',
            'description',
            'is_public',
            'share_token',
            'supplier',
            'supplier_name',
            'supplier_display_name',
            'price',
            'currency',
            'package_image_url',
            'video_link',
            'is_active',
            'created_at',
            'updated_at',
            'columns_count',
        ]
        read_only_fields = ['id', 'slug', 'share_token', 'created_at', 'updated_at']
    
    def get_package_image_url(self, obj):
        """Get the full URL for the package image."""
        if obj.package_image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.package_image.url)
            return obj.package_image.url
        return None


class ItineraryBoardPublicSerializer(ItineraryBoardListSerializer):
    """
    Teaser shown to anyone browsing boards (list and detail).
    Excludes the paid content (columns/cards) and the internal share_token;
    buyers get the full board from CustomerItineraryBoardDetailView.
    """

    class Meta(ItineraryBoardListSerializer.Meta):
        fields = [f for f in ItineraryBoardListSerializer.Meta.fields if f != 'share_token']
        read_only_fields = fields


class ItineraryBoardDetailSerializer(serializers.ModelSerializer):
    """Detailed serializer for board detail views."""
    
    columns = ItineraryColumnSerializer(many=True, read_only=True)
    columns_count = serializers.IntegerField(source='columns.count', read_only=True)
    supplier_name = serializers.CharField(source='effective_supplier_name', read_only=True)
    package_image_url = serializers.SerializerMethodField()
    
    class Meta:
        model = ItineraryBoard
        fields = [
            'id',
            'title',
            'slug',
            'description',
            'is_public',
            'share_token',
            'supplier',
            'supplier_name',
            'supplier_display_name',
            'price',
            'currency',
            'package_image_url',
            'video_link',
            'is_active',
            'created_at',
            'updated_at',
            'columns',
            'columns_count',
        ]
        read_only_fields = ['id', 'slug', 'share_token', 'created_at', 'updated_at']
    
    def get_package_image_url(self, obj):
        """Get the full URL for the package image."""
        if obj.package_image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.package_image.url)
            return obj.package_image.url
        return None


class ItineraryBoardCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating boards."""

    supplier = serializers.PrimaryKeyRelatedField(
        queryset=SupplierProfile.objects.all(),
        required=False,
    )

    class Meta:
        model = ItineraryBoard
        fields = [
            'id',
            'title',
            'description',
            'is_public',
            'price',
            'currency',
            'package_image',
            'video_link',
            'is_active',
            'supplier',
            'supplier_display_name',
            'slug',
            'share_token',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'slug', 'share_token', 'created_at', 'updated_at']

    def validate_title(self, value):
        """Validate title is not empty."""
        if not value or not value.strip():
            raise serializers.ValidationError("Judul wajib diisi.")
        return value.strip()

    def validate_supplier_display_name(self, value):
        if value is None:
            return ""
        return value.strip()

    def validate(self, attrs):
        request = self.context.get("request")
        is_staff = bool(request and getattr(request.user, "is_staff", False))
        if not self.instance and is_staff and not attrs.get("supplier"):
            raise serializers.ValidationError(
                {"supplier": "Supplier wajib diisi saat membuat board."}
            )
        return attrs


class ItineraryColumnCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating columns."""
    
    class Meta:
        model = ItineraryColumn
        fields = [
            'id',
            'board',
            'title',
            'description',
            'order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ItineraryCardCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating cards."""
    
    def update(self, instance, validated_data):
        """Handle cover_image deletion when empty string is sent."""
        # Check request data directly for empty string (FormData sends empty strings differently)
        request = self.context.get('request')
        if request and hasattr(request, 'data'):
            cover_image_in_request = request.data.get('cover_image')
            # If empty string is sent, it means delete the image
            if cover_image_in_request == "":
                instance.cover_image = None
                # Remove from validated_data to avoid setting it again
                validated_data.pop('cover_image', None)
        
        return super().update(instance, validated_data)

    def validate_description(self, value):
        """Strip unsafe HTML from the rich-text description."""
        from backend.sanitize import sanitize_rich_text
        return sanitize_rich_text(value)

    class Meta:
        model = ItineraryCard
        fields = [
            'id',
            'column',
            'title',
            'description',
            'start_time',
            'end_time',
            'date',
            'location_name',
            'location_address',
            'latitude',
            'longitude',
            'cover_image',
            'order',
            'created_by',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ItineraryCardAttachmentCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating attachments."""
    
    class Meta:
        model = ItineraryCardAttachment
        fields = [
            'id',
            'card',
            'file',
            'name',
            'file_type',
            'file_size',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']
    
    def validate_file(self, value):
        """Validate file is provided and is an allowed image/document type."""
        if not value:
            raise serializers.ValidationError("File wajib diisi.")
        from backend.uploads import validate_attachment
        return validate_attachment(value)
    
    def validate(self, attrs):
        """Auto-populate file_type and file_size if file is provided."""
        if 'file' in attrs and attrs['file']:
            file = attrs['file']
            # Auto-detect file type
            if 'file_type' not in attrs or not attrs['file_type']:
                import mimetypes
                file_type, _ = mimetypes.guess_type(file.name)
                attrs['file_type'] = file_type or file.name.split('.')[-1] if '.' in file.name else 'unknown'
            
            # Auto-calculate file size
            if 'file_size' not in attrs or not attrs['file_size']:
                attrs['file_size'] = file.size
            
            # Auto-set name if not provided
            if 'name' not in attrs or not attrs['name']:
                attrs['name'] = file.name
        
        return attrs


class ItineraryCardChecklistCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating checklists."""
    
    class Meta:
        model = ItineraryCardChecklist
        fields = [
            'id',
            'card',
            'title',
            'items',
            'order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
    
    def validate_items(self, value):
        """Validate items structure."""
        if not isinstance(value, list):
            raise serializers.ValidationError("Items harus berupa array.")
        
        for item in value:
            if not isinstance(item, dict):
                raise serializers.ValidationError("Setiap item harus berupa objek.")
            if 'text' not in item:
                raise serializers.ValidationError("Setiap item harus memiliki field 'text'.")
            if 'id' not in item:
                raise serializers.ValidationError("Setiap item harus memiliki field 'id'.")
            if 'completed' not in item:
                item['completed'] = False

        return value


class ItineraryTransactionSerializer(serializers.ModelSerializer):
    """Serializer for itinerary transactions."""
    
    customer_email = serializers.EmailField(source='customer.email', read_only=True)
    customer_full_name = serializers.CharField(source='customer.customer_profile.full_name', read_only=True, allow_null=True)
    customer_phone = serializers.CharField(source='customer.customer_profile.contact_phone', read_only=True, allow_null=True)
    board_title = serializers.CharField(source='board.title', read_only=True)
    board_slug = serializers.CharField(source='board.slug', read_only=True)
    supplier_name = serializers.CharField(source='board.supplier.company_name', read_only=True, allow_null=True)
    supplier_bank_name = serializers.CharField(source='board.supplier.bank_name', read_only=True, allow_null=True)
    supplier_bank_account_name = serializers.CharField(source='board.supplier.bank_account_name', read_only=True, allow_null=True)
    supplier_bank_account_number = serializers.CharField(source='board.supplier.bank_account_number', read_only=True, allow_null=True)
    is_access_valid = serializers.SerializerMethodField()
    payment_reviewed_by_email = serializers.EmailField(source='payment_reviewed_by.email', read_only=True, allow_null=True)
    
    class Meta:
        model = ItineraryTransaction
        fields = [
            'id',
            'board',
            'board_title',
            'board_slug',
            'customer',
            'customer_email',
            'customer_full_name',
            'customer_phone',
            'supplier_name',
            'supplier_bank_name',
            'supplier_bank_account_name',
            'supplier_bank_account_number',
            'status',
            'amount',
            'departure_date',
            'arrival_date',
            'created_at',
            'activated_at',
            'expires_at',
            'completed_at',
            'transaction_number',
            'external_reference',
            'notes',
            'is_access_valid',
            'promo_code',
            'promo_discount_amount',
            # Payment fields
            'payment_amount',
            'payment_transfer_date',
            'payment_proof_image',
            'payment_status',
            'payment_reviewed_by',
            'payment_reviewed_by_email',
            'payment_reviewed_at',
        ]
        read_only_fields = [
            'id',
            'board_title',
            'board_slug',
            'customer_email',
            'customer_full_name',
            'customer_phone',
            'supplier_name',
            'amount',
            'created_at',
            'activated_at',
            'expires_at',
            'completed_at',
            'transaction_number',
            'is_access_valid',
            'payment_reviewed_by',
            'payment_reviewed_by_email',
            'payment_reviewed_at',
        ]
    
    def get_is_access_valid(self, obj):
        """Check if customer currently has valid access."""
        return obj.is_access_valid()


class ItineraryTransactionCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating itinerary transactions."""

    # Only boards that are on sale can be purchased.
    board = serializers.PrimaryKeyRelatedField(
        queryset=ItineraryBoard.objects.filter(is_public=True, is_active=True)
    )
    promo_code = serializers.CharField(required=False, allow_blank=True, max_length=50)

    class Meta:
        model = ItineraryTransaction
        fields = [
            'id',
            'board',
            'departure_date',
            'arrival_date',
            'notes',
            'promo_code',
            'created_at',
            'transaction_number',
            'status',
            'amount',
        ]
        read_only_fields = [
            'id',
            'created_at',
            'transaction_number',
            'status',
            'amount',
        ]

    def validate(self, data):
        """Validate that departure_date is before arrival_date and promo if provided."""
        departure_date = data.get('departure_date')
        arrival_date = data.get('arrival_date')

        if departure_date and arrival_date:
            if departure_date > arrival_date:
                raise serializers.ValidationError({
                    'arrival_date': 'Tanggal kembali harus setelah tanggal keberangkatan.'
                })

        # Validate promo code if provided
        promo_code = data.get('promo_code', '').strip().upper()  # Normalize to uppercase
        board = data.get('board')
        if board and promo_code:
            from travel.models import PromoCode
            amount = board.price
            try:
                promo = PromoCode.objects.get(code__iexact=promo_code)
                user = self.context.get('request').user if self.context.get('request') else None
                is_valid, msg = promo.is_valid_for_amount(amount, "ITINERARY", user=user)
                if not is_valid:
                    raise serializers.ValidationError({'promo_code': msg})
                data['_promo'] = promo
                data['_promo_discount_amount'] = promo.calculate_discount(amount)
                data['promo_code'] = promo.code
            except PromoCode.DoesNotExist:
                raise serializers.ValidationError({'promo_code': 'Kode promo tidak valid.'})
        else:
            data['_promo'] = None
            data['_promo_discount_amount'] = 0

        return data

    @db_transaction.atomic
    def create(self, validated_data):
        """
        Create transaction with promo support. The purchase and its promo usage
        are saved together: a retry returns the saved purchase, so usage missed
        the first time would never be recorded.
        """
        from travel.models import PromoCode
        from django.db.models import F

        promo = validated_data.pop('_promo', None)
        promo_discount_amount = validated_data.pop('_promo_discount_amount', 0)
        promo_code_str = validated_data.pop('promo_code', '')

        board = validated_data['board']
        amount = board.price - promo_discount_amount if promo_discount_amount > 0 else board.price

        validated_data['amount'] = amount
        validated_data['promo_code'] = promo_code_str if promo else ''
        validated_data['promo_discount_amount'] = promo_discount_amount

        transaction = super().create(validated_data)

        # Increment promo usage counter with race condition protection
        if promo and promo_discount_amount > 0:
            PromoCode.objects.filter(pk=promo.pk).update(times_used=F('times_used') + 1)
            # Record per-user usage for per-user limit enforcement
            if transaction.customer_id:
                from travel.models import PromoCodeUsage
                PromoCodeUsage.objects.create(promo_code=promo, user_id=transaction.customer_id)

        return transaction


class ItineraryTransactionPaymentUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating payment information on itinerary transactions."""
    
    class Meta:
        model = ItineraryTransaction
        fields = [
            'payment_amount',
            'payment_transfer_date',
            'payment_proof_image',
        ]
    
    def update(self, instance, validated_data):
        """Update payment information and set payment status to PENDING."""
        instance.payment_amount = validated_data.get('payment_amount', instance.payment_amount)
        instance.payment_transfer_date = validated_data.get('payment_transfer_date', instance.payment_transfer_date)
        
        # Handle image upload
        if 'payment_proof_image' in validated_data:
            instance.payment_proof_image = validated_data['payment_proof_image']
        
        # Set payment status to PENDING when payment is uploaded
        instance.payment_status = 'PENDING'
        instance.save()
        
        return instance


class ItineraryTransactionListSerializer(serializers.ModelSerializer):
    """Serializer for listing itinerary transactions."""
    
    customer_email = serializers.EmailField(source='customer.email', read_only=True)
    customer_full_name = serializers.CharField(source='customer.customer_profile.full_name', read_only=True, allow_null=True)
    customer_phone = serializers.CharField(source='customer.customer_profile.contact_phone', read_only=True, allow_null=True)
    board_title = serializers.CharField(source='board.title', read_only=True)
    board_slug = serializers.CharField(source='board.slug', read_only=True)
    supplier_name = serializers.CharField(source='board.supplier.company_name', read_only=True, allow_null=True)
    is_access_valid = serializers.SerializerMethodField()
    
    class Meta:
        model = ItineraryTransaction
        fields = [
            'id',
            'board',
            'board_title',
            'board_slug',
            'customer_email',
            'customer_full_name',
            'customer_phone',
            'supplier_name',
            'status',
            'departure_date',
            'arrival_date',
            'activated_at',
            'expires_at',
            'transaction_number',
            'is_access_valid',
            'created_at',
            'amount',
            'promo_code',
            'promo_discount_amount',
            # Payment fields
            'payment_amount',
            'payment_status',
        ]
        read_only_fields = [
            'id',
            'board',
            'board_title',
            'board_slug',
            'customer_email',
            'customer_full_name',
            'customer_phone',
            'supplier_name',
            'transaction_number',
            'is_access_valid',
            'created_at',
            'activated_at',
            'expires_at',
            'amount',
            'payment_amount',
            'payment_status',
        ]
    
    def get_is_access_valid(self, obj):
        """Check if customer currently has valid access."""
        return obj.is_access_valid()
