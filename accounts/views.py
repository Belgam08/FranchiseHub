
from django.shortcuts import render, redirect
from django.contrib.auth.models import User
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_POST


def register(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password')
        confirm_password = request.POST.get('confirm_password')

        if not username or not email:
            messages.error(request, 'Username and email are required.')
            return redirect('register')

        if password != confirm_password:
            messages.error(request, 'Passwords do not match.')
            return redirect('register')

        if User.objects.filter(username=username).exists():
            messages.error(request, 'Username already exists.')
            return redirect('register')

        try:
            validate_password(
                password,
                user=User(username=username, email=email),
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
            return redirect('register')

        user = User.objects.create_user(
    username=username,
    email=email,
    password=password
)
        from .models import UserProfile
        UserProfile.objects.get_or_create(user=user)

        messages.success(request, 'Registration successful. Please log in.')
        return redirect('login')

    return render(request, 'register.html')


def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)
            return redirect('dashboard_home')

        messages.error(request, 'Invalid username or password.')

    return render(request, 'login.html')


@login_required
@require_POST
def user_logout(request):
    logout(request)
    return redirect('home')
