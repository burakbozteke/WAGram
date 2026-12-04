"""Associate WAGram build 11 with a public external TestFlight group and submit it for beta review."""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt

APP_ID = "6832218872"
BUILD_ID = "63cc3024-2f2c-4150-a8c8-695e98ccb165"
GROUP_NAME = "WAGram External Beta"
BASE = "https://api.appstoreconnect.apple.com/v1"
BETA_DESCRIPTIONS = {
    "tr": (
        "WAGram, mevcut Telegram hesabınızla kullanılan bağımsız bir iPhone ve iPad istemcisidir. "
        "Sohbetleri, hikâyeleri, sesli ve görüntülü aramaları, Türkçe/İngilizce arayüzü ve "
        "VoiceOver erişilebilirlik özelliklerini test edin. Çevrimdışı demoyu açmak için "
        "‘Başlayın’a dokunun, Telefon Numarası alanına +9995550001 yazıp Devam’ı seçin. "
        "Demo SMS veya parola gerektirmez ve boş örnek listeler içerir. Canlı özellikler "
        "için kendi Telegram hesabınız gerekir."
    ),
    "en-US": (
        "WAGram is an independent iPhone and iPad client for existing Telegram accounts. "
        "Test chats, stories, voice and video calls, the Turkish and English interfaces, "
        "and VoiceOver accessibility features. To open the offline demo, choose Get Started, "
        "enter +9995550001 in Phone Number, then choose Continue. The demo needs no SMS or "
        "password and contains empty sample lists. Live features require your own Telegram account."
    ),
}
SUPPORT_URL = "https://burakbozteke.com.tr/support?app=wagram"
PRIVACY_URL = "https://burakbozteke.com.tr/apps/wagram/privacy"
BETA_WHATS_NEW = {
    "tr": "VoiceOver ile giriş, sohbet gezinmesi, sesli mesaj oynatma, bildirimler, sesli ve görüntülü arama ve grup görüşmesine katılma.",
    "en-US": "Test VoiceOver navigation, chat browsing, audio message playback, notifications, voice and video calls, and joining group calls.",
}


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Required GitHub Actions secret is missing: {name}")
    return value


key_id = required("ASC_KEY_ID")
issuer_id = required("ASC_ISSUER_ID")
private_key = required("ASC_PRIVATE_KEY")
contact = {
    "contactFirstName": required("ASC_CONTACT_FIRST_NAME"),
    "contactLastName": required("ASC_CONTACT_LAST_NAME"),
    "contactEmail": required("ASC_CONTACT_EMAIL"),
    "contactPhone": required("ASC_CONTACT_PHONE"),
    "demoAccountRequired": False,
    "notes": (
        "WAGram has a built-in offline demo. Launch the app, choose Get Started, "
        "enter +9995550001 in the Phone Number field, and choose Continue. "
        "No SMS or password is required. Review Chats, Stories, Calls, and Me. "
        "The demo uses empty chat and story lists and an empty call history; "
        "it does not connect to Telegram. Live features require an authorized "
        "Telegram account and cannot be reviewed through the offline demo."
    ),
}


def token():
    now = int(time.time())
    return jwt.encode(
        {"iss": issuer_id, "iat": now, "exp": now + 900, "aud": "appstoreconnect-v1"},
        private_key,
        algorithm="ES256",
        headers={"kid": key_id, "typ": "JWT"},
    )


def api(method, path, body=None):
    headers = {"Authorization": f"Bearer {token()}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read()
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise RuntimeError(f"App Store Connect API returned HTTP {error.code}: {detail}") from None


def ensure_beta_descriptions():
    query = urllib.parse.urlencode({"filter[app]": APP_ID, "limit": "200"})
    localizations = api("GET", f"/betaAppLocalizations?{query}").get("data", [])
    by_locale = {item.get("attributes", {}).get("locale"): item for item in localizations}
    for locale, description in BETA_DESCRIPTIONS.items():
        current = by_locale.get(locale)
        if current:
            localization_id = current["id"]
            api("PATCH", f"/betaAppLocalizations/{localization_id}", {"data": {
                "type": "betaAppLocalizations",
                "id": localization_id,
                "attributes": {
                    "description": description,
                    "feedbackEmail": contact["contactEmail"],
                    "marketingUrl": SUPPORT_URL,
                    "privacyPolicyUrl": PRIVACY_URL,
                },
            }})
        else:
            api("POST", "/betaAppLocalizations", {"data": {
                "type": "betaAppLocalizations",
                "attributes": {
                    "locale": locale,
                    "description": description,
                    "feedbackEmail": contact["contactEmail"],
                    "marketingUrl": SUPPORT_URL,
                    "privacyPolicyUrl": PRIVACY_URL,
                },
                "relationships": {"app": {"data": {"type": "apps", "id": APP_ID}}},
            }})
    print("Saved Turkish and English TestFlight beta descriptions.")


def ensure_build_localizations():
    localizations = api("GET", f"/builds/{BUILD_ID}/betaBuildLocalizations?limit=200").get("data", [])
    existing = {item.get("attributes", {}).get("locale") for item in localizations}
    for locale, whats_new in BETA_WHATS_NEW.items():
        if locale in existing:
            continue
        api("POST", "/betaBuildLocalizations", {"data": {
            "type": "betaBuildLocalizations",
            "attributes": {"locale": locale, "whatsNew": whats_new},
            "relationships": {"build": {"data": {"type": "builds", "id": BUILD_ID}}},
        }})
    print("Ensured Turkish and English build test notes are present.")


def main():
    build = api("GET", f"/builds/{BUILD_ID}?fields[builds]=processingState,expired,version")
    build_data = build.get("data", {})
    attrs = build_data.get("attributes", {})
    if attrs.get("processingState") != "VALID" or attrs.get("expired"):
        raise RuntimeError("The selected WAGram build is not valid and unexpired.")

    api("PATCH", f"/betaAppReviewDetails/{APP_ID}", {
        "data": {"type": "betaAppReviewDetails", "id": APP_ID, "attributes": contact}
    })
    print("Updated TestFlight beta review contact and offline demo notes.")
    ensure_beta_descriptions()
    ensure_build_localizations()

    query = urllib.parse.urlencode({"filter[app]": APP_ID, "limit": "200"})
    groups = api("GET", f"/betaGroups?{query}").get("data", [])
    group = next((item for item in groups if item.get("attributes", {}).get("name") == GROUP_NAME), None)
    if group is None:
        created = api("POST", "/betaGroups", {"data": {
            "type": "betaGroups",
            "attributes": {
                "name": GROUP_NAME,
                "publicLinkEnabled": True,
                "publicLinkLimitEnabled": True,
                "publicLinkLimit": 10000,
                "feedbackEnabled": True,
            },
            "relationships": {"app": {"data": {"type": "apps", "id": APP_ID}}},
        }})
        group = created["data"]
    else:
        group_id = group["id"]
        group = api("PATCH", f"/betaGroups/{group_id}", {"data": {
            "type": "betaGroups", "id": group_id,
            "attributes": {
                "publicLinkEnabled": True,
                "publicLinkLimitEnabled": True,
                "publicLinkLimit": 10000,
                "feedbackEnabled": True,
            },
        }}).get("data", group)

    group_id = group["id"]
    group_attrs = group.get("attributes", {})
    if not group_attrs.get("publicLinkEnabled"):
        group = api("GET", f"/betaGroups/{group_id}?fields[betaGroups]=publicLinkEnabled,publicLink,publicLinkLimit,publicLinkLimitEnabled")
        group_attrs = group.get("data", {}).get("attributes", {})

    # App Store Connect may grant CREATE/DELETE but deny GET_RELATED on this
    # relationship to API keys. Adding an existing to-many relationship is
    # idempotent, so submit the linkage directly instead of probing it first.
    api("POST", f"/betaGroups/{group_id}/relationships/builds", {
        "data": [{"type": "builds", "id": BUILD_ID}]
    })
    print("Associated build 11 with the public external beta group (up to 10,000 testers).")

    existing_submissions = api("GET", f"/betaAppReviewSubmissions?filter[build]={BUILD_ID}&limit=200")
    if not existing_submissions.get("data"):
        api("POST", "/betaAppReviewSubmissions", {"data": {
            "type": "betaAppReviewSubmissions",
            "relationships": {"build": {"data": {"type": "builds", "id": BUILD_ID}}},
        }})
        print("Submitted build 11 for Apple external beta review.")
    else:
        print("A beta review submission already exists; left it unchanged.")

    group = api("GET", f"/betaGroups/{group_id}?fields[betaGroups]=name,publicLinkEnabled,publicLink,publicLinkLimit,publicLinkLimitEnabled")
    final_attrs = group.get("data", {}).get("attributes", {})
    link = final_attrs.get("publicLink")
    if link:
        print(f"TestFlight public link: {link}")
    else:
        print("The public group is configured; App Store Connect has not returned its link yet.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
