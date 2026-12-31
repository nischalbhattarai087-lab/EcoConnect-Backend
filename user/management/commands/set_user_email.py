from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

User = get_user_model()


class Command(BaseCommand):
    help = (
        'Set or fix the email address of an existing user without deleting data. '
        'Example: python manage.py set_user_email samyog samyog@example.com'
    )

    def add_arguments(self, parser):
        parser.add_argument('username', help='Existing username to update')
        parser.add_argument('email', help='New email address (stored lowercased)')

    def handle(self, *args, **options):
        username = options['username']
        email = options['email'].strip().lower()

        try:
            validate_email(email)
        except ValidationError:
            raise CommandError(f'"{email}" is not a valid email address.')

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            raise CommandError(f'No user found with username "{username}".')

        duplicate = (
            User.objects.filter(email__iexact=email)
            .exclude(pk=user.pk)
            .exists()
        )
        if duplicate:
            raise CommandError(
                f'The email "{email}" is already used by another account.'
            )

        user.email = email
        user.save(update_fields=['email'])
        self.stdout.write(
            self.style.SUCCESS(
                f'Updated email for user "{username}" to "{email}".'
            )
        )
