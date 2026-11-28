"""
Prepare a LOCAL database for security/pentest.py (DEBUG only):

    python manage.py seed_demo --password "<strong password>"
    python manage.py shell < security/make_pen_env.py      # writes pen_env.json

Adds a second gym ("Attacker Gym") with its own owner and member, a second
trainer at the demo gym, and writes access/refresh tokens for every test user.
"""
import json

from django.conf import settings
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.trainers.models import Trainer

assert settings.DEBUG, "Only for a local development database."
a = Gym.objects.get(slug="demo-gym")
b, _ = Gym.objects.get_or_create(slug="attacker", defaults={"name": "Attacker Gym", "email": "boss@attacker.example"})


def make(username, email, gym, role):
    user, _ = User.objects.get_or_create(email=email, defaults={"username": username})
    user.set_password("Attack-Strong-2026!")
    user.save()
    GymMembership.objects.get_or_create(gym=gym, user=user, defaults={"role": role})
    return user


make("pen_ob", "owner@attacker.example", b, "owner")
make("pen_mb", "member@attacker.example", b, "member")
coach2 = make("pen_t2", "coach2@demo-gym.pk", a, "trainer")
Trainer.objects.get_or_create(gym=a, user=coach2)
out = {"A": str(a.id), "B": str(b.id), "tokens": {}}
for email in ["owner@demo-gym.pk", "manager@demo-gym.pk", "frontdesk@demo-gym.pk", "trainer@demo-gym.pk",
              "member1@demo-gym.pk", "member2@demo-gym.pk", "owner@attacker.example", "member@attacker.example",
              "coach2@demo-gym.pk"]:
    token = RefreshToken.for_user(User.objects.get(email=email))
    out["tokens"][email] = {"access": str(token.access_token), "refresh": str(token)}
json.dump(out, open("pen_env.json", "w"))
print("pen_env.json written")
