from django.urls import path
from . import views
from . import volunteer_workflow
from . import sponsor_api
from . import homepage_highlights
from . import gallery_api
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("admin/gallery/publish/", gallery_api.GalleryPublish.as_view()),
    path("admin/gallery/events/", gallery_api.GalleryEvents.as_view()),
    path("gallery/<int:pk>/image/", gallery_api.GalleryFile.as_view()),
    path("gallery/<int:pk>/thumbnail/", gallery_api.GalleryFile.as_view(), {"thumbnail": True}),
    path("homepage-highlights/", homepage_highlights.PublicHighlights.as_view(), name="homepage-highlights"),
    path("admin/homepage-toppers/", homepage_highlights.StaffTopperListCreate.as_view(), name="admin-homepage-toppers"),
    path("admin/homepage-toppers/<int:pk>/", homepage_highlights.StaffTopperDetail.as_view(), name="admin-homepage-topper-detail"),
    path("admin/homepage-toppers/<int:pk>/status/", homepage_highlights.StaffTopperStatus.as_view(), name="admin-homepage-topper-status"),
    path("admin/homepage-videos/", homepage_highlights.StaffVideoListCreate.as_view(), name="admin-homepage-videos"),
    path("admin/homepage-videos/<int:pk>/", homepage_highlights.StaffVideoDetail.as_view(), name="admin-homepage-video-detail"),
    path("admin/homepage-videos/<int:pk>/status/", homepage_highlights.StaffVideoStatus.as_view(), name="admin-homepage-video-status"),
    path("events/", views.EventListView.as_view(), name="events-list"),
    path("admin/events/", views.AdminEventListCreateView.as_view(), name="admin-events"),
    path("admin/events/<int:pk>/", views.AdminEventDetailView.as_view(), name="admin-event-detail"),
    path("admin/events/<int:pk>/status/", views.AdminEventStatusView.as_view(), name="admin-event-status"),
    path("sponsors/", sponsor_api.PublicSponsorList.as_view(), name="sponsors-list"),
    path("admin/sponsors/", sponsor_api.StaffSponsorListCreate.as_view(), name="admin-sponsors"),
    path("admin/sponsors/events/", sponsor_api.SponsorEventList.as_view(), name="admin-sponsor-events"),
    path("admin/sponsors/<int:pk>/", sponsor_api.StaffSponsorDetail.as_view(), name="admin-sponsor-detail"),
    path("admin/sponsors/<int:pk>/status/", sponsor_api.StaffSponsorStatus.as_view(), name="admin-sponsor-status"),
    # ── Public endpoints ──────────────────────────────────────────────────────
    path("news-ticker/", views.NewsTickerListView.as_view(), name="news-ticker-list"),
    path("teams/", views.TeamListView.as_view(), name="team-list"),
    path("matches/", views.MatchListView.as_view(), name="match-list"),
    path("management/", views.ManagementListView.as_view(), name="management-list"),
    path("gallery/", gallery_api.PublicGallery.as_view(), name="gallery-list"),
    path("volunteers/", views.VolunteerListView.as_view(), name="volunteer-list"),
    path("volunteer-enquiries/", volunteer_workflow.PublicVolunteerEnquiryView.as_view(), name="volunteer-enquiries"),
    path("admin/volunteer-enquiries/", volunteer_workflow.StaffVolunteerEnquiriesView.as_view(), name="admin-volunteer-enquiries"),
    path("volunteer-application/", volunteer_workflow.MyVolunteerApplicationView.as_view(), name="my-volunteer-application"),
    path("volunteer-application/card/", volunteer_workflow.MyVolunteerCardView.as_view(), name="my-volunteer-card"),
    path("volunteer-application/<int:pk>/documents/<str:kind>/", volunteer_workflow.VolunteerDocumentView.as_view(), name="volunteer-document"),
    path("volunteer-application/<int:pk>/documents/<str:kind>/<int:document_id>/", volunteer_workflow.VolunteerDocumentView.as_view(), name="volunteer-document-item"),
    path("admin/volunteer-applications/", volunteer_workflow.StaffVolunteerApplicationsView.as_view(), name="staff-volunteer-applications"),
    path("admin/volunteer-applications/<int:pk>/", volunteer_workflow.StaffVolunteerApplicationDetailView.as_view(), name="staff-volunteer-application"),
    path("admin/volunteer-applications/<int:pk>/card/", volunteer_workflow.StaffVolunteerCardView.as_view(), name="staff-volunteer-card"),
    path("register/payment-order/", views.TeamRegistrationPaymentOrderView.as_view(), name="register-payment-order"),
    path("register/", views.TeamRegistrationCreateView.as_view(), name="register"),
    path("register/<int:pk>/players/", views.TeamRegistrationPlayersBulkView.as_view(), name="register-players"),
    path("register/<int:pk>/receipt/", views.TeamRegistrationReceiptDownloadView.as_view(), name="register-receipt-download"),
    path("exam/registrations/", views.ExamRegistrationCreateView.as_view(), name="exam-registration-create"),
    path("exam/results/lookup/", views.ExamResultLookupView.as_view(), name="exam-result-lookup"),
    path("exam/results/admit-card/download/", views.ExamAdmitCardDownloadView.as_view(), name="exam-admit-card-download"),
    path("exam/results/certificate/download/", views.ExamCertificateDownloadView.as_view(), name="exam-certificate-download"),
    path("exam/portal/content/", views.ExamPortalContentView.as_view(), name="exam-portal-content"),
    path("exam/important-dates/", views.ExamImportantDateListView.as_view(), name="exam-important-dates"),
    path("exam/support-schools/", views.ExamSupportSchoolListView.as_view(), name="exam-support-schools"),
    path("exam/syllabus/", views.ExamSyllabusItemListView.as_view(), name="exam-syllabus"),
    path("exam/sample-papers/", views.ExamSamplePaperListView.as_view(), name="exam-sample-papers"),
    path("exam/centers/", views.ExamCenterDetailListView.as_view(), name="exam-centers"),
    path("exam/faqs/", views.ExamFaqListView.as_view(), name="exam-faqs"),
    path("exam/complaints/", views.ComplaintCreateAPIView.as_view(), name="exam-complaint-create"),
    path("exam/complaints/status/", views.ExamComplaintStatusView.as_view(), name="exam-complaint-status"),

    # ── Admin endpoints (require Token auth + is_staff) ───────────────────────
    path("admin/complaints/", views.AdminComplaintListAPIView.as_view(), name="admin-complaint-list"),
    path("admin/complaints/<int:pk>/", views.AdminComplaintDetailAPIView.as_view(), name="admin-complaint-detail"),
    path("admin/login/", views.AdminLoginView.as_view(), name="admin-login"),
    path("admin/me/", views.AdminMeView.as_view(), name="admin-me"),
    path("admin/exam/registrations/", views.AdminExamListView.as_view(), name="admin-exam-list"),
    path("admin/exam/registrations/<int:pk>/", views.AdminExamDetailView.as_view(), name="admin-exam-detail"),
    path("admin/exam/registrations/<int:pk>/generate-docs/", views.AdminGenerateExamDocumentsView.as_view(), name="admin-exam-generate-docs"),
    path("admin/exam/registrations/export/csv/", views.AdminExamExportCSVView.as_view(), name="admin-exam-export-csv"),
    path("admin/exam/registrations/import/", views.AdminExamImportStudentsView.as_view(), name="admin-exam-import-students"),
    path("admin/exam/registrations/import-marks/", views.AdminExamImportMarksView.as_view(), name="admin-exam-import-marks"),
    path("admin/exam/registrations/upload-test-copies/", views.AdminExamUploadTestCopiesView.as_view(), name="admin-exam-upload-test-copies"),
]

urlpatterns += [
    path("admin/volunteers/", views.AdminVolunteerListCreateView.as_view(), name="admin-volunteer-list"),
    path("admin/volunteers/<int:pk>/", views.AdminVolunteerDetailView.as_view(), name="admin-volunteer-detail"),
    path("admin/gallery/", gallery_api.StaffGallery.as_view(), name="admin-gallery-list"),
    path("admin/gallery/<int:pk>/", gallery_api.StaffGalleryDetail.as_view(), name="admin-gallery-detail"),
    path("admin/management/", views.AdminManagementListCreateView.as_view(), name="admin-management-list"),
    path("admin/management/<int:pk>/", views.AdminManagementDetailView.as_view(), name="admin-management-detail"),
    path("admin/news-ticker/", views.AdminNewsTickerListCreateView.as_view(), name="admin-news-ticker-list"),
    path("admin/news-ticker/<int:pk>/", views.AdminNewsTickerDetailView.as_view(), name="admin-news-ticker-detail"),
    path("admin/exam/important-dates/", views.AdminExamImportantDateListCreateView.as_view(), name="admin-exam-important-date-list"),
    path("admin/exam/important-dates/<int:pk>/", views.AdminExamImportantDateDetailView.as_view(), name="admin-exam-important-date-detail"),
    path("admin/exam/support-schools/", views.AdminExamSupportSchoolListCreateView.as_view(), name="admin-exam-support-school-list"),
    path("admin/exam/support-schools/<int:pk>/", views.AdminExamSupportSchoolDetailView.as_view(), name="admin-exam-support-school-detail"),
    path("admin/exam/syllabus/", views.AdminExamSyllabusItemListCreateView.as_view(), name="admin-exam-syllabus-list"),
    path("admin/exam/syllabus/<int:pk>/", views.AdminExamSyllabusItemDetailView.as_view(), name="admin-exam-syllabus-detail"),
    path("admin/exam/sample-papers/", views.AdminExamSamplePaperListCreateView.as_view(), name="admin-exam-sample-paper-list"),
    path("admin/exam/sample-papers/<int:pk>/", views.AdminExamSamplePaperDetailView.as_view(), name="admin-exam-sample-paper-detail"),
    path("admin/exam/centers/", views.AdminExamCenterDetailListCreateView.as_view(), name="admin-exam-center-list"),
    path("admin/exam/centers/<int:pk>/", views.AdminExamCenterDetailDetailView.as_view(), name="admin-exam-center-detail"),
    path("admin/exam/faqs/", views.AdminExamFaqListCreateView.as_view(), name="admin-exam-faq-list"),
    path("admin/exam/faqs/<int:pk>/", views.AdminExamFaqDetailView.as_view(), name="admin-exam-faq-detail"),
]


if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
