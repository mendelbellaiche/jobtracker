from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import redirect, render
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.views.decorators.http import require_POST

from .forms import LoginForm, SignUpForm, StyledPasswordResetForm, StyledSetPasswordForm


def signup_view(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Bienvenue {user.username}, ton compte a été créé.")
            return redirect(settings.LOGIN_REDIRECT_URL)
    else:
        form = SignUpForm()

    return render(request, "accounts/signup.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    next_url = request.POST.get("next") or request.GET.get("next", "")

    if request.method == "POST":
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f"Content de te revoir, {user.username} !")

            # Sécurité : on ne redirige que vers une URL de notre propre site
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect(settings.LOGIN_REDIRECT_URL)
    else:
        form = LoginForm(request)

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "Tu es bien déconnecté.")
    return redirect("accounts:login")


# --- Mot de passe perdu -------------------------------------------------------

INTERNAL_RESET_SESSION_TOKEN = "_password_reset_token"
RESET_URL_TOKEN = "set-password"


def password_reset_request(request):
    """Étape 1 : l'utilisateur saisit son e-mail, on lui envoie un lien."""
    if request.method == "POST":
        form = StyledPasswordResetForm(request.POST)
        if form.is_valid():
            form.save(
                request=request,
                use_https=request.is_secure(),
                subject_template_name="accounts/emails/password_reset_subject.txt",
                email_template_name="accounts/emails/password_reset_email.txt",
            )
            # Même message que l'e-mail existe ou non : on ne révèle pas qui est inscrit
            messages.info(
                request,
                "Si un compte existe avec cette adresse, un e-mail de réinitialisation vient d'être envoyé.",
            )
            return redirect("accounts:login")
    else:
        form = StyledPasswordResetForm()

    return render(request, "accounts/password_reset.html", {"form": form})


def _get_user_from_uidb64(uidb64):
    User = get_user_model()
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        return User._default_manager.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None


def password_reset_confirm(request, uidb64, token):
    """Étape 2 : l'utilisateur clique sur le lien et choisit un nouveau mot de passe."""
    user = _get_user_from_uidb64(uidb64)

    if user is None:
        return render(request, "accounts/password_reset_confirm.html", {"validlink": False})

    if token != RESET_URL_TOKEN:
        # Premier passage avec le vrai jeton dans l'URL : on le met en session
        # et on redirige vers une URL qui ne contient plus le jeton.
        if default_token_generator.check_token(user, token):
            request.session[INTERNAL_RESET_SESSION_TOKEN] = token
            return redirect("accounts:password_reset_confirm", uidb64=uidb64, token=RESET_URL_TOKEN)
        return render(request, "accounts/password_reset_confirm.html", {"validlink": False})

    session_token = request.session.get(INTERNAL_RESET_SESSION_TOKEN)
    if not default_token_generator.check_token(user, session_token):
        return render(request, "accounts/password_reset_confirm.html", {"validlink": False})

    if request.method == "POST":
        form = StyledSetPasswordForm(user, request.POST)
        if form.is_valid():
            form.save()
            del request.session[INTERNAL_RESET_SESSION_TOKEN]
            messages.success(request, "Ton mot de passe a été modifié. Tu peux te connecter.")
            return redirect("accounts:login")
    else:
        form = StyledSetPasswordForm(user)

    return render(request, "accounts/password_reset_confirm.html", {"form": form, "validlink": True})
