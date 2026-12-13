from core.storage import PrivateMediaStorage


# Admit cards contain student profile data and must stay outside public MEDIA_URL.
private_admit_card_storage = PrivateMediaStorage()
private_omr_storage = PrivateMediaStorage()
