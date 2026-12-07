from django import forms

from .models import Comment, Reply


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["author_nick","content"]
        labels = {
            "author_nick":"Pseudonim Autora",
            "content":"Treść",
        }
        widgets = {
            "author_nick": forms.TextInput(attrs={"class": "form-control"}),
            "content": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }
class ReplyForm(forms.ModelForm):
    class Meta:
        model = Reply
        fields = ["content"]
        labels = {
            "content":"Zawartość",
        }
        widgets = {
            "content": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }
