from django.urls import path
from . import views, views_availability, views_public_profile

urlpatterns = [
    # Distinct path: '' would be shadowed by GeoRootRouterView at the project root,
    # making redirect('landing') loop onto the router instead of rendering this page.
    path('bienvenida/', views.landing_page, name='landing'),
    path('no-disponible/', views.geo_blocked_page, name='geo_blocked'),
    path('tutors/', views.TutorSelectionView.as_view(), name='tutor_selection'),
    path('sessions/request/<int:tutor_id>/', views.RequestSessionView.as_view(), name='request_session'),
    path('sessions/<int:session_id>/complete/', views.CompleteSessionView.as_view(), name='complete_session'),
    path('sessions/<int:session_id>/reschedule/', views.RescheduleSessionView.as_view(), name='reschedule_session'),
    path('sessions/<int:session_id>/student-reschedule/', views.StudentRescheduleSessionView.as_view(), name='student_reschedule_session'),
    path('sessions/<int:session_id>/update-meeting/', views.UpdateMeetingUrlView.as_view(), name='update_meeting_url'),
    path('sessions/<int:session_id>/meeting/', views.MeetingRoomView.as_view(), name='meeting_room'),
    path('notifications/read/<int:notif_id>/', views.mark_notification_read, name='mark_notification_read'),

    # Tutor session history
    path('tutor/historial/', views.TutorSessionHistoryView.as_view(), name='tutor_session_history'),

    # Session resources — Form A (URLs) and Form B (PDFs)
    path('sessions/<int:session_id>/urls/', views.SessionUrlUpdateView.as_view(), name='session_urls_update'),
    path('sessions/<int:pk>/send-resources/', views.SendResourcesToStudentView.as_view(), name='send_resources_to_student'),
    path('sessions/<int:session_id>/materials/upload/', views.SessionMaterialUploadView.as_view(), name='session_materials_upload'),
    path('material/<int:material_pk>/delete/', views.SessionMaterialDeleteView.as_view(), name='session_material_delete'),

    # Session rating
    path('sessions/<int:session_id>/rate/', views.RateSessionView.as_view(), name='rate_session'),

    # Report tutor
    path('report/', views.FileReportView.as_view(), name='file_report'),
    path('report/student/<int:session_id>/', views.TutorReportStudentView.as_view(), name='report_student'),

    # Institutions API
    path('api/institutions/', views.institution_search_api, name='institution_search_api'),

    # ── Disponibilidad del tutor ──────────────────────────────────────────
    path('tutor/horarios/', views_availability.TutorAvailabilityListView.as_view(), name='tutor_availability'),
    path('tutor/horarios/crear-bloque/', views_availability.TutorAvailabilityCreateBlockView.as_view(), name='tutor_availability_create_block'),
    path('tutor/horarios/agregar-slot/', views_availability.TutorAvailabilityAddSlotView.as_view(), name='tutor_availability_add_slot'),
    path('tutor/horarios/<int:pk>/eliminar-slot/', views_availability.TutorAvailabilityDeleteSlotView.as_view(), name='tutor_availability_delete_slot'),
    path('tutor/horarios/cancelar-bloque/', views_availability.TutorAvailabilityDeleteBlockView.as_view(), name='tutor_availability_delete_block'),

    # ── API pública para estudiantes ──────────────────────────────────────
    path('api/tutors/<int:tutor_id>/available-slots/', views_availability.tutor_available_slots_api, name='tutor_available_slots_api'),

    # ── Perfil público del tutor ──────────────────────────────────────────
    path('tutors/<int:tutor_id>/profile/', views_public_profile.TutorPublicProfileView.as_view(), name='tutor_public_profile'),
    path('tutor/profile/public/edit/', views_public_profile.TutorEditPublicProfileView.as_view(), name='tutor_edit_public_profile'),
]
