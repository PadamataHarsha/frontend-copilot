from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


FormFieldType = Literal[
	"TextInput",
	"NumberInput",
	"EmailInput",
	"PasswordInput",
	"TextArea",
	"DatePicker",
	"TimePicker",
	"Select",
	"SearchInput",
	"Checkbox",
	"RadioGroup",
	"Toggle",
	"FileUpload",
	"Heading",
	"Text",
	"Alert",
	"SummaryCard",
	"Divider",
]

ValidationRuleType = Literal[
	"required",
	"min_length",
	"max_length",
	"min_value",
	"max_value",
	"pattern",
	"email",
	"phone",
	"date",
	"date_range",
	"file_type",
	"file_size",
	"custom",
]

ConditionalOperator = Literal[
	"equals",
	"not_equals",
	"contains",
	"greater_than",
	"less_than",
	"is_checked",
]

ButtonVariant = Literal["primary", "secondary", "danger", "ghost"]
RuleValue = str | int | float | bool | None
ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


def _trim_string(value: object) -> object:
	return value.strip() if isinstance(value, str) else value


def _trim_optional_string(value: object) -> object:
	if isinstance(value, str):
		return value.strip() or None
	return value


class FormRequest(BaseModel):
	requirement: str = Field(min_length=10, max_length=10_000)

	@field_validator("requirement", mode="before")
	@classmethod
	def trim_requirement(cls, value: object) -> object:
		return _trim_string(value)


class ValidationRule(BaseModel):
	type: ValidationRuleType
	value: RuleValue = None
	message: str = Field(min_length=1)

	@field_validator("message", mode="before")
	@classmethod
	def trim_message(cls, value: object) -> object:
		return _trim_string(value)


class ConditionalRule(BaseModel):
	depends_on: str = Field(min_length=1, pattern=ID_PATTERN)
	operator: ConditionalOperator
	value: RuleValue

	@field_validator("depends_on", mode="before")
	@classmethod
	def trim_dependency_id(cls, value: object) -> object:
		return _trim_string(value)


class FormField(BaseModel):
	id: str = Field(min_length=1, pattern=ID_PATTERN)
	type: FormFieldType
	label: str = Field(min_length=1, max_length=120)
	placeholder: str | None = Field(default=None, max_length=160)
	help_text: str | None = Field(default=None, max_length=240)
	required: bool
	options: list[str] = Field(default_factory=list, max_length=20)
	validation_rules: list[ValidationRule] = Field(
		default_factory=list,
		max_length=8,
	)
	conditional_rule: ConditionalRule | None = None

	@field_validator("id", "label", mode="before")
	@classmethod
	def trim_required_strings(cls, value: object) -> object:
		return _trim_string(value)

	@field_validator("placeholder", "help_text", mode="before")
	@classmethod
	def trim_optional_strings(cls, value: object) -> object:
		return _trim_optional_string(value)

	@field_validator("options", mode="before")
	@classmethod
	def normalize_options(cls, values: object) -> object:
		if not isinstance(values, list):
			return values

		normalized: list[object] = []
		seen: set[str] = set()
		for value in values:
			if not isinstance(value, str):
				normalized.append(value)
				continue

			option = value.strip()
			if not option:
				continue

			normalized_option = option.casefold()
			if normalized_option in seen:
				raise ValueError("Options must be unique after normalization.")
			seen.add(normalized_option)
			normalized.append(option)

		return normalized

	@model_validator(mode="after")
	def validate_type_specific_rules(self) -> "FormField":
		if self.type in ("Select", "RadioGroup") and not self.options:
			raise ValueError(f"{self.type} fields must include at least one option.")

		file_rule_types = {"file_type", "file_size"}
		if self.type != "FileUpload" and any(
			rule.type in file_rule_types for rule in self.validation_rules
		):
			raise ValueError("File validation rules are only valid for FileUpload fields.")

		return self


class FormSection(BaseModel):
	id: str = Field(min_length=1, pattern=ID_PATTERN)
	title: str = Field(min_length=1, max_length=120)
	description: str | None = Field(default=None, max_length=300)
	fields: list[FormField] = Field(min_length=1, max_length=15)

	@field_validator("id", "title", mode="before")
	@classmethod
	def trim_required_strings(cls, value: object) -> object:
		return _trim_string(value)

	@field_validator("description", mode="before")
	@classmethod
	def trim_description(cls, value: object) -> object:
		return _trim_optional_string(value)


class FormAction(BaseModel):
	id: str = Field(min_length=1, pattern=ID_PATTERN)
	label: str = Field(min_length=1, max_length=120)
	variant: ButtonVariant

	@field_validator("id", "label", mode="before")
	@classmethod
	def trim_strings(cls, value: object) -> object:
		return _trim_string(value)


class ResponsiveRule(BaseModel):
	breakpoint: str = Field(min_length=1)
	behavior: str = Field(min_length=1)

	@field_validator("breakpoint", "behavior", mode="before")
	@classmethod
	def trim_strings(cls, value: object) -> object:
		return _trim_string(value)


class FormResponse(BaseModel):
	form_name: str = Field(min_length=1, max_length=100)
	form_description: str = Field(min_length=1, max_length=300)
	sections: list[FormSection] = Field(min_length=1, max_length=8)
	actions: list[FormAction] = Field(min_length=1, max_length=6)
	responsive_rules: list[ResponsiveRule] = Field(min_length=1, max_length=5)

	@field_validator("form_name", "form_description", mode="before")
	@classmethod
	def trim_required_strings(cls, value: object) -> object:
		return _trim_string(value)

	@model_validator(mode="after")
	def validate_form_relationships(self) -> "FormResponse":
		section_ids = [section.id for section in self.sections]
		if len(section_ids) != len(set(section_ids)):
			raise ValueError("Section IDs must be unique.")

		fields = [field for section in self.sections for field in section.fields]
		field_ids = [field.id for field in fields]
		if len(field_ids) != len(set(field_ids)):
			raise ValueError("Field IDs must be unique across the form.")

		action_ids = [action.id for action in self.actions]
		if len(action_ids) != len(set(action_ids)):
			raise ValueError("Action IDs must be unique.")

		known_field_ids = set(field_ids)
		for field in fields:
			rule = field.conditional_rule
			if rule is None:
				continue
			if rule.depends_on == field.id:
				raise ValueError("A field cannot depend on itself.")
			if rule.depends_on not in known_field_ids:
				raise ValueError(
					"Conditional dependencies must reference another field in the form."
				)

		return self
