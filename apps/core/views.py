from django.shortcuts import render


def app_shell(request):
    """Server-rendered entry point for the FitNexus application shell."""
    return render(request, "core/app_shell.html")
