from django.shortcuts import render


def members_page(request):
    return render(request, "memberships/members.html")
