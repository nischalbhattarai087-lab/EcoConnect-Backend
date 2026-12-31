from django.conf import settings
from django.core.mail import send_mail
from django.utils.html import escape


def send_password_reset_otp_email(user, otp):
    subject = 'EcoConnect password reset code'
    name = user.first_name or user.email
    body = (
        f'Hi {name},\n\n'
        f'Your EcoConnect verification code is {otp}. '
        'It expires in 5 minutes.\n'
        'If you did not request this, ignore this email.'
    )

    html_body = f"""\
<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px 12px;background-color:#f1f6f2;font-family:Arial,Helvetica,sans-serif;color:#20392e;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
                 style="max-width:520px;background-color:#ffffff;border-radius:12px;overflow:hidden;">
            <tr>
              <td style="padding:24px 32px;background-color:#176b45;color:#ffffff;">
                <p style="margin:0;font-size:13px;font-weight:bold;letter-spacing:1.5px;text-transform:uppercase;">
                  EcoConnect
                </p>
                <h1 style="margin:12px 0 0;font-size:24px;line-height:1.3;font-weight:bold;">
                  Reset your password
                </h1>
              </td>
            </tr>
            <tr>
              <td style="padding:32px;">
                <p style="margin:0 0 16px;font-size:16px;line-height:1.5;">Hi {escape(name)},</p>
                <p style="margin:0 0 20px;font-size:15px;line-height:1.6;color:#50665a;">
                  Use this verification code to reset your EcoConnect password:
                </p>
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                  <tr>
                    <td align="center"
                        style="padding:18px 12px;background-color:#edf6ef;border:1px solid #dcebe0;border-radius:8px;color:#176b45;font-size:30px;font-weight:bold;letter-spacing:8px;">
                      {escape(otp)}
                    </td>
                  </tr>
                </table>
                <p style="margin:20px 0 0;font-size:14px;line-height:1.6;color:#50665a;">
                  This code expires in <strong>5 minutes</strong>. If you didn’t request a password reset,
                  you can safely ignore this email.
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:16px 32px;background-color:#f7faf8;color:#718078;font-size:12px;line-height:1.5;">
                EcoConnect · Growing a greener community
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""

    send_mail(
        subject,
        body,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        html_message=html_body,
        fail_silently=False,
    )
