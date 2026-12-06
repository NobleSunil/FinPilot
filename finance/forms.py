from django import forms

from finance.models import Budget, Category, RecurringItem, Transaction


class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ("kind", "amount", "date", "category", "description")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [
            (Transaction.Kind.EXPENSE, "Expense"),
            (Transaction.Kind.INCOME, "Income"),
        ]
        qs = Category.objects.filter(user=user)
        if self.is_bound:
            submitted_kind = self.data.get("kind")
            if submitted_kind in (Category.Kind.INCOME, Category.Kind.EXPENSE):
                qs = qs.filter(kind=submitted_kind)
        self.fields["category"].queryset = qs
        self.fields["category"].required = True

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("kind")
        category = cleaned.get("category")
        if category and kind and category.kind != kind:
            self.add_error("category", "Selected category does not match the transaction kind.")
        if category and self.user and category.user_id != self.user.id:
            self.add_error("category", "Invalid category selection.")
        return cleaned


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "kind", "is_essential")

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        name = (cleaned.get("name") or "").strip()
        kind = cleaned.get("kind")
        cleaned["name"] = name
        if name and kind and self.user:
            qs = Category.objects.filter(user=self.user, name=name, kind=kind)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error("name", "You already have a category with this name and kind.")
        return cleaned


class BudgetForm(forms.ModelForm):
    month = forms.DateField(
        input_formats=["%Y-%m", "%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}),
    )

    class Meta:
        model = Budget
        fields = ("category", "month", "limit_amount")

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(
            user=user,
            kind=Category.Kind.EXPENSE,
        )

    def clean_month(self):
        month_val = self.cleaned_data["month"]
        return month_val.replace(day=1)

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        month_val = cleaned.get("month")
        if category and self.user:
            if category.user_id != self.user.id or category.kind != Category.Kind.EXPENSE:
                self.add_error("category", "Select one of your expense categories.")
        if category and month_val and self.user:
            qs = Budget.objects.filter(user=self.user, category=category, month=month_val)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error("category", "A budget for this category and month already exists.")
        return cleaned


class RecurringItemForm(forms.ModelForm):
    class Meta:
        model = RecurringItem
        fields = ("name", "kind", "amount", "category", "frequency", "is_active")

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        qs = Category.objects.filter(user=user)
        if self.is_bound:
            submitted_kind = self.data.get("kind")
            if submitted_kind in (Category.Kind.INCOME, Category.Kind.EXPENSE):
                qs = qs.filter(kind=submitted_kind)
        self.fields["category"].queryset = qs
        self.fields["category"].required = True

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("kind")
        category = cleaned.get("category")
        if category and kind and category.kind != kind:
            self.add_error("category", "Selected category does not match the recurring item kind.")
        if category and self.user and category.user_id != self.user.id:
            self.add_error("category", "Invalid category selection.")
        return cleaned
