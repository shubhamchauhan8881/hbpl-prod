import tempfile
from io import BytesIO
from uuid import uuid4
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient
from .models import GalleryImage, Event

class GalleryBulkTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.fields = [GalleryImage._meta.get_field(n) for n in ("image", "private_image", "thumbnail")]
        self.storages = [f.storage for f in self.fields]
        for field in self.fields:
            field.storage = FileSystemStorage(location=self.directory.name)
        self.staff = get_user_model().objects.create_superuser(username="gallery-test-staff", email="staff@example.test", password="test")
        self.student = get_user_model().objects.create_user(username="gallery-test-student", password="test")
        self.client = APIClient()
        self.client.force_authenticate(self.staff)
        self.event = Event.objects.create(title="Synthetic gallery test", date="2026-12-11T10:00:00Z")
    def tearDown(self):
        for field, storage in zip(self.fields, self.storages):
            field.storage = storage
        self.directory.cleanup()
    def photo(self):
        data = BytesIO()
        Image.new("RGB", (800,600), "navy").save(data, "JPEG")
        return SimpleUploadedFile("test.jpg", data.getvalue(), content_type="image/jpeg")
    def upload(self, key=None, invalid=False):
        return self.client.post("/api/admin/gallery/", {"image": SimpleUploadedFile("bad.jpg", b"not an image") if invalid else self.photo(), "title":"Synthetic caption", "category":"Action", "event":self.event.pk, "upload_key":str(key or uuid4())}, format="multipart")
    def test_fifty_mixed_files_retry_publish_and_privacy(self):
        keys = [uuid4() for _ in range(50)]
        saved = []
        for i,key in enumerate(keys):
            response = self.upload(key, invalid=i>=47)
            self.assertEqual(response.status_code, 400 if i>=47 else 201)
            if i<47:
                saved.append(response.data["id"])
        self.assertEqual(GalleryImage.objects.count(),47)
        self.assertEqual(self.upload(keys[0]).status_code,200)
        self.assertEqual(GalleryImage.objects.count(),47)
        for key in keys[47:]:
            self.assertEqual(self.upload(key).status_code,201)
        self.assertEqual(GalleryImage.objects.count(),50)
        anonymous = APIClient()
        self.assertEqual(anonymous.get("/api/gallery/").data,[])
        self.assertEqual(anonymous.get(f"/api/gallery/{saved[0]}/image/").status_code,404)
        self.assertEqual(anonymous.get(f"/api/gallery/{saved[0]}/thumbnail/").status_code,404)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.upload().status_code,403)
        self.assertEqual(self.client.get(f"/api/gallery/{saved[0]}/thumbnail/").status_code,404)
        self.assertEqual(self.client.patch("/api/admin/gallery/publish/",{"ids":saved[:5],"published":True},format="json").status_code,403)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.patch("/api/admin/gallery/publish/",{"ids":saved[:5],"published":True},format="json").status_code,200)
        public = anonymous.get("/api/gallery/").data
        self.assertEqual(len(public),5)
        self.assertTrue(all(item["event"]==self.event.pk for item in public))
        response=anonymous.get(f"/api/gallery/{saved[0]}/thumbnail/")
        self.assertEqual(response.status_code,200)
        with Image.open(BytesIO(b"".join(response.streaming_content))) as thumb:
            self.assertLessEqual(max(thumb.size),640)
        self.assertEqual(self.client.patch(f"/api/admin/gallery/{saved[0]}/",{"title":"Edited caption"},format="json").status_code,200)
        self.assertEqual(anonymous.get("/api/gallery/").data[0]["title"],"Edited caption")
        self.client.patch("/api/admin/gallery/publish/",{"ids":[saved[0]],"published":False},format="json")
        self.assertEqual(len(anonymous.get("/api/gallery/").data),4)
        self.assertEqual(anonymous.get(f"/api/gallery/{saved[0]}/image/").status_code,404)
    def test_invalid_dimensions_and_size(self):
        tiny=BytesIO()
        Image.new("RGB",(10,10)).save(tiny,"PNG")
        for file in (SimpleUploadedFile("tiny.png",tiny.getvalue()), SimpleUploadedFile("big.jpg",b"x"*(10*1024*1024+1))):
            response=self.client.post("/api/admin/gallery/",{"category":"Action","image":file},format="multipart")
            self.assertEqual(response.status_code,400)
        self.assertEqual(GalleryImage.objects.count(),0)


    def test_legacy_unpublish_removes_public_file(self):
        photo=GalleryImage.objects.create(title="Legacy",category="Action",image=self.photo())
        storage=photo.image.storage
        old_name=photo.image.name
        self.assertTrue(storage.exists(old_name))
        response=self.client.patch("/api/admin/gallery/publish/",{"ids":[photo.pk],"published":False},format="json")
        self.assertEqual(response.status_code,200)
        self.assertFalse(storage.exists(old_name))
        photo.refresh_from_db()
        self.assertTrue(photo.private_image)
        self.assertTrue(photo.thumbnail)
        self.assertEqual(APIClient().get(f"/api/gallery/{photo.pk}/thumbnail/").status_code,404)
        response=self.client.get(f"/api/gallery/{photo.pk}/thumbnail/")
        self.assertEqual(response.status_code,200)
        response.close()
