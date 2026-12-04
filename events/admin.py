from django.contrib import admin

from .models import Classification, Comment, Event, LLMSuggestion, PromptTemplate, Reply

admin.site.register(Event)
admin.site.register(Comment)
admin.site.register(Classification)
admin.site.register(Reply)
admin.site.register(PromptTemplate)
admin.site.register(LLMSuggestion)