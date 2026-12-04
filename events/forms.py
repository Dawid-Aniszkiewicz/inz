from django import forms

from .models import Comment


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["author_nick","content"]
        labels = {
            "author_nick":"Pseudonim Autora",
            "content":"Treść",
        }