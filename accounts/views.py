from django.contrib.auth import login
from django.urls import reverse_lazy
from django.views import generic

from .forms import CustomUserCreationForm


class SignUpView(generic.CreateView):
    form_class = CustomUserCreationForm
    success_url = reverse_lazy('home')
    template_name = 'registration/signup.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        # Log the new user in; otherwise "home" just bounces them to the login page.
        login(self.request, self.object, backend='django.contrib.auth.backends.ModelBackend')
        return response
