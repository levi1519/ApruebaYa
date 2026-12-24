from django.urls import path

from . import views

app_name = 'simulators'

urlpatterns = [
    # Internal webhook from ai_proxy (no auth session — uses shared secret)
    path('internal/generation-callback/', views.SimulatorGenerationCallbackView.as_view(), name='generation_callback'),

    # Student routes
    path('', views.SimulatorListView.as_view(), name='list'),
    path('<int:pk>/', views.SimulatorDetailView.as_view(), name='detail'),
    path('<int:pk>/start/', views.SimulatorStartView.as_view(), name='start'),
    path('<int:pk>/attempt/<int:attempt_pk>/', views.SimulatorAttemptView.as_view(), name='attempt'),
    path('<int:pk>/attempt/<int:attempt_pk>/submit/', views.SimulatorSubmitView.as_view(), name='submit'),
    path('<int:pk>/attempt/<int:attempt_pk>/results/', views.SimulatorResultsView.as_view(), name='results'),
    path('<int:pk>/attempt/<int:attempt_pk>/save-answer/', views.SimulatorAnswerSaveView.as_view(), name='save_answer'),

    # Tutor routes — AI generation
    path('generate/<int:session_pk>/', views.SimulatorGenerateView.as_view(), name='generate'),
    path('<int:pk>/generation-status/', views.SimulatorGenerationStatusView.as_view(), name='generation_status_probe'),
    path('<int:pk>/attempt/<int:attempt_pk>/reinforce/', views.ReinforcementGenerateView.as_view(), name='reinforce'),

    # Tutor routes — Manual creation
    path('manual/create/<int:session_pk>/', views.SimulatorManualCreateView.as_view(), name='manual_create'),
    path('manual/create/<int:session_pk>/question/save/', views.ManualQuestionSaveView.as_view(), name='manual_question_save_first'),
    path('manual/<int:pk>/question/save/', views.ManualQuestionSaveView.as_view(), name='manual_question_save'),
    path('manual/<int:pk>/question/<int:question_pk>/delete/', views.ManualQuestionDeleteView.as_view(), name='manual_question_delete'),
    path('manual/<int:pk>/publish/', views.SimulatorPublishView.as_view(), name='publish'),
    path('manual/<int:pk>/discard/', views.ManualSimulatorDiscardView.as_view(), name='manual_discard'),
    path('<int:pk>/delete-approved/', views.ApprovedSimulatorDeleteView.as_view(), name='delete_approved'),

    # Tutor routes — Post-IA editing
    path('<int:pk>/edit/', views.SimulatorEditView.as_view(), name='edit'),
    path('<int:pk>/question/<int:question_pk>/inline-edit/', views.QuestionInlineEditView.as_view(), name='question_inline_edit'),
    path('<int:pk>/question/<int:question_pk>/inline-delete/', views.QuestionInlineDeleteView.as_view(), name='question_inline_delete'),
    path('<int:pk>/question/inline-add/', views.QuestionInlineAddView.as_view(), name='question_inline_add'),
    path('<int:pk>/approve/', views.SimulatorApproveView.as_view(), name='approve'),
    path('<int:pk>/reject/', views.SimulatorRejectView.as_view(), name='reject'),
]
