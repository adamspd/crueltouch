# client/views.py
import json
import os

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import FileResponse, HttpRequest, HttpResponseServerError, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_POST
from validate_email import validate_email

from administration.models import Invoice
from administration.pdf_utils import perform_invoice_generation
from utils.crueltouch_utils import check, send_client_email, send_email_admin
from .forms import RegistrationForm
from .models import Album, Photo, UserClient

User = get_user_model()


# --- Auth Views ---

def register_page(request: HttpRequest):
    if request.user.is_authenticated:
        return redirect('client:client_homepage')

    if request.method == 'POST':
        # Honeypot: people never see the "website" field, bots fill it in. Reply as if it worked, create nothing.
        if request.POST.get('website'):
            messages.success(request, f"Account was created for {request.POST.get('first_name', '')}")
            return redirect('client:login')

        form = RegistrationForm(request.POST)
        email = request.POST.get('email', '')

        # 1. Email Validation
        is_valid = validate_email(
                email_address=email,
                check_format=True,
                check_blacklist=True,
                check_dns=False,
                check_smtp=False
        )

        if not is_valid:
            messages.error(request, 'Invalid email address')
            return redirect('client:register')

        # 2. Name Validation (Kept your custom utility)
        if check(data=request.POST.get('first_name', '')):
            messages.error(request, 'First name contains invalid characters')
            return redirect('client:register')

        if form.is_valid():
            user = form.save()
            # Fixed string representation bug from original code
            name = form.cleaned_data.get('first_name')
            messages.success(request, f'Account was created for {name}')
            return redirect('client:login')
    else:
        form = RegistrationForm()

    return render(request, 'client/login_registration/register.html', {'form': form})


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    """Choosing a password from an emailed link also completes the first-login change."""

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.user.first_login:
            form.user.set_not_first_login()
        return response


def _email_required_reset(request, email):
    """
    Accounts whose temporary password was disabled (see require_password_reset)
    can only set a new one through a link sent to their own inbox.
    """
    user = UserClient.objects.filter(email__iexact=email, first_login=True, is_active=True).first()
    if user is None or user.has_usable_password():
        return False

    link = request.build_absolute_uri(reverse('password_reset_confirm', args=[
        urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)]))
    sent = send_client_email(
            user.email, "Reset your password", "Password reset",
            f"Hello {user.first_name}, for your security, please choose a new password.", "Tchiiz Studio",
            "Reset password", "Reset password", link
    )
    if sent:
        messages.info(request, "For your security, choose a new password. We emailed you a link.")
    else:
        messages.error(request, "We could not send the reset email. Please try again later.")
    return True


def login_page(request: HttpRequest):
    # Already authenticated?
    if request.user.is_authenticated:
        return _redirect_after_login(request.user)

    if request.method == 'POST':
        email = request.POST.get('email')
        password = request.POST.get('password')

        if not email or not password:
            messages.error(request, 'Email and password are required')
            return render(request, 'client/login_registration/login.html')

        if _email_required_reset(request, email):
            return render(request, 'client/login_registration/login.html')

        user = authenticate(request, email=email, password=password)

        if user is None:
            messages.info(request, 'Username or Password is incorrect')
            return render(request, 'client/login_registration/login.html')

        login(request, user)
        return _redirect_after_login(user)

    return render(request, 'client/login_registration/login.html')


def logout_user(request):
    """
    Logout and redirect based on role.
    """
    if not request.user.is_authenticated:
        return redirect('client:login')

    # Capture role before logging out
    is_admin = request.user.is_superuser or request.user.is_staff
    logout(request)

    return redirect('administration:login' if is_admin else 'client:login')


def _redirect_after_login(user):
    """Helper to route users based on role/status"""
    if user.has_to_change_password:
        return redirect("administration:must_change_password", user.pk)

    if user.is_staff or user.is_superuser:
        return redirect('administration:index')

    return redirect('client:client_homepage')


# --- Dashboard & Features ---

@login_required(login_url='/client/login')
def index(request: HttpRequest):
    """Client Dashboard"""
    user = request.user

    # Fetch album
    try:
        album = Album.objects.get(owner=user)
        total_photos = album.photos.count()
        favorite_photos = album.photos.filter(is_favorite=True).count()
    except Album.DoesNotExist:
        album = None
        total_photos = 0
        favorite_photos = 0

    # Fetch bookings (Soft dependency preserved)
    bookings = []
    try:
        from appointment.models import Appointment
        bookings = Appointment.objects.filter(client=user).order_by('-created_at')[:5]
    except ImportError:
        pass

    return render(request, 'client/client_view/index.html', {
        'album': album,
        'user': user,
        'total_photos': total_photos,
        'favorite_photos': favorite_photos,
        'bookings': bookings,
        'invoice_count': Invoice.objects.filter(client=user).count(),
        'outstanding_count': Invoice.objects.filter(client=user).exclude(
            status__in=[Invoice.STATUS_PAID, Invoice.STATUS_CANCELLED]
        ).count(),
    })


@login_required(login_url='/client/login')
def user_album_details(request: HttpRequest, pk: int):
    # Used get() instead of get_object_or_404 to match your exact error handling style
    try:
        selected_album = Album.objects.get(id=pk, owner=request.user)
        selected_album.set_viewed()  # Using your model method
    except Album.DoesNotExist:
        messages.error(request, 'Album not found or access denied')
        return redirect('client:client_homepage')

    return render(request, 'client/client_view/photo_details.html', {
        'album': selected_album
    })


@login_required(login_url='/client/login')
@require_POST
def toggle_favorite(request: HttpRequest):
    """
    Cleaned up AJAX handler.
    """
    # 1. Handle JSON (Modern) or Form Data (Legacy)
    photo_id = None
    if request.headers.get('Content-Type') == 'application/json':
        try:
            data = json.loads(request.body)
            photo_id = data.get('photo_id')
        except json.JSONDecodeError:
            pass
    else:
        photo_id = request.POST.get('photo_id')

    if not photo_id:
        return JsonResponse({'error': 'Missing photo_id'}, status=400)

    # 2. Logic
    try:
        photo = Photo.objects.get(id=photo_id)

        # Verify ownership via Album
        if not Album.objects.filter(owner=request.user, photos=photo).exists():
            return JsonResponse({'error': 'Access denied'}, status=403)

        if photo.is_favorite:
            photo.set_not_favorite()
            action = 'disliked'
        else:
            photo.set_favorite()
            action = 'liked'

        return JsonResponse({'status': 'ok', 'action': action})

    except Photo.DoesNotExist:
        return JsonResponse({'error': 'Photo not found'}, status=404)


@login_required(login_url='/client/login')
def invoice_list(request):
    invoices = Invoice.objects.filter(client=request.user).order_by('-created_at', '-id')
    page_obj = Paginator(invoices, 20).get_page(request.GET.get('page'))
    return render(request, 'client/client_view/invoices.html', {'page_obj': page_obj, 'invoices': page_obj.object_list})


@login_required(login_url='/client/login')
def invoice_detail(request, invoice_number):
    invoice = get_object_or_404(Invoice, invoice_number=invoice_number, client=request.user)
    return render(request, 'client/client_view/invoice_detail.html', {'invoice': invoice})


@login_required(login_url='/client/login')
def invoice_pdf(request, invoice_number):
    invoice = get_object_or_404(Invoice, invoice_number=invoice_number, client=request.user)
    path = invoice.get_path()
    if not os.path.exists(path):
        try:
            path = perform_invoice_generation(invoice, request)
        except Exception:
            return HttpResponseServerError('Failed to generate invoice PDF.')
    return FileResponse(open(path, 'rb'), content_type='application/pdf', as_attachment=False, filename=os.path.basename(path))


# --- Profile Management (Restored) ---

@login_required(login_url='/client/login')
def edit_profile(request):
    user = request.user

    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        phone_number = request.POST.get('phone_number', '').strip()
        address = request.POST.get('address', '').strip()

        if not first_name:
            messages.error(request, 'First name is required')
            return redirect('client:edit_profile')

        # Using your 'check' utility
        if check(data=first_name):
            messages.error(request, 'First name contains invalid characters')
            return redirect('client:edit_profile')

        user.first_name = first_name
        user.last_name = last_name
        user.phone_number = phone_number
        user.address = address
        user.save()

        messages.success(request, 'Profile updated successfully')
        return redirect('client:client_homepage')

    return render(request, 'client/client_view/edit_profile.html', {
        'user': user
    })


@login_required(login_url='/client/login')
def change_password(request):
    if request.method == 'POST':
        current_password = request.POST.get('current_password')
        new_password = request.POST.get('new_password')
        confirm_password = request.POST.get('confirm_password')

        # 1. Verify Current
        if not request.user.check_password(current_password):
            messages.error(request, 'Current password is incorrect')
            return redirect('client:change_password')

        # 2. Verify Match
        if new_password != confirm_password:
            messages.error(request, 'New passwords do not match')
            return redirect('client:change_password')

        # 3. Verify against AUTH_PASSWORD_VALIDATORS
        try:
            validate_password(new_password, request.user)
        except ValidationError as e:
            for message in e.messages:
                messages.error(request, message)
            return redirect('client:change_password')

        # 4. Save
        request.user.set_password(new_password)
        request.user.save()

        messages.success(request, 'Password changed successfully. Please login again.')
        logout(request)
        return redirect('client:login')

    return render(request, 'client/client_view/change_password.html')


@login_required(login_url='/client/login')
@require_POST
def finish_selection(request: HttpRequest, pk: int):
    """The client says they finished choosing: tell the owner by email."""
    album = get_object_or_404(Album, id=pk, owner=request.user)
    liked = album.get_photos_liked_count()
    key = f"selection-sent-{album.pk}"

    if not liked:
        messages.error(request, 'Select at least one photo first.')
    elif not cache.add(key, True, timeout=600):
        messages.info(request, 'Your selection was already sent.')
    elif send_email_admin(
            "A client finished choosing photos",
            f"{request.user.get_full_name()} ({request.user.email}) selected {liked} photo(s). "
            "See them under liked photos in the administration."):
        messages.success(request, 'Thank you, your selection was sent.')
    else:
        cache.delete(key)
        messages.error(request, 'Your selection could not be sent. Please try again later.')

    return redirect('client:album_details', pk=album.pk)
