from app.schemas.form import FormResponse


class FormService:
	@staticmethod
	def generate(_requirement: str) -> FormResponse:
		return FormResponse(
			form_name="Personal Loan Application",
			form_description="Apply for a personal loan.",
			sections=[
				{
					"id": "applicant-details",
					"title": "Applicant Details",
					"description": "Provide personal and contact information.",
					"fields": [
						{
							"id": "full-name",
							"type": "TextInput",
							"label": "Full name",
							"placeholder": "Enter full name",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Full name is required.",
								}
							],
						},
						{
							"id": "email-address",
							"type": "EmailInput",
							"label": "Email address",
							"placeholder": "Enter email address",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Email address is required.",
								},
								{
									"type": "email",
									"message": "Enter a valid email address.",
								},
							],
						},
						{
							"id": "mobile-number",
							"type": "TextInput",
							"label": "Mobile number",
							"placeholder": "Enter mobile number",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Mobile number is required.",
								},
								{
									"type": "phone",
									"message": "Enter a valid mobile number.",
								},
							],
						},
						{
							"id": "date-of-birth",
							"type": "DatePicker",
							"label": "Date of birth",
							"placeholder": "Select date of birth",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Date of birth is required.",
								},
								{
									"type": "date",
									"message": "Enter a valid date.",
								},
							],
						},
					],
				},
				{
					"id": "employment-details",
					"title": "Employment Details",
					"description": "Share employment and income details.",
					"fields": [
						{
							"id": "employment-type",
							"type": "Select",
							"label": "Employment type",
							"placeholder": "Select employment type",
							"required": True,
							"options": [
								"Salaried",
								"Self-employed",
								"Retired",
								"Other",
							],
							"validation_rules": [
								{
									"type": "required",
									"message": "Employment type is required.",
								}
							],
						},
						{
							"id": "employer-name",
							"type": "TextInput",
							"label": "Employer name",
							"placeholder": "Enter employer name",
							"required": True,
							"conditional_rule": {
								"depends_on": "employment-type",
								"operator": "equals",
								"value": "Salaried",
							},
							"validation_rules": [
								{
									"type": "required",
									"message": "Employer name is required.",
								}
							],
						},
						{
							"id": "monthly-income",
							"type": "NumberInput",
							"label": "Monthly income",
							"placeholder": "Enter monthly income",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Monthly income is required.",
								},
								{
									"type": "min_value",
									"value": 0,
									"message": "Enter a non-negative income.",
								},
							],
						},
					],
				},
				{
					"id": "loan-details",
					"title": "Loan Details",
					"description": "Choose the requested amount and terms.",
					"fields": [
						{
							"id": "requested-amount",
							"type": "NumberInput",
							"label": "Requested amount",
							"placeholder": "Enter requested amount",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Requested amount is required.",
								},
								{
									"type": "min_value",
									"value": 1,
									"message": "Enter an amount above zero.",
								},
								{
									"type": "max_value",
									"value": 1_000_000,
									"message": "Enter an amount within the supported range.",
								},
							],
						},
						{
							"id": "repayment-term",
							"type": "Select",
							"label": "Repayment term",
							"placeholder": "Select repayment term",
							"required": True,
							"options": ["12 months", "24 months", "36 months", "60 months"],
							"validation_rules": [
								{
									"type": "required",
									"message": "Repayment term is required.",
								}
							],
						},
						{
							"id": "loan-purpose",
							"type": "TextArea",
							"label": "Loan purpose",
							"placeholder": "Describe the intended purpose",
							"required": False,
						},
					],
				},
				{
					"id": "supporting-documents",
					"title": "Supporting Documents",
					"description": "Attach documents to support the application.",
					"fields": [
						{
							"id": "income-proof",
							"type": "FileUpload",
							"label": "Income proof",
							"placeholder": "Choose an income proof file",
							"required": False,
							"validation_rules": [
								{
									"type": "file_type",
									"value": "pdf,jpg,png",
									"message": "Use a PDF, JPG, or PNG file.",
								},
								{
									"type": "file_size",
									"value": 10,
									"message": "File must be no larger than 10 MB.",
								},
							],
						},
						{
							"id": "identity-proof",
							"type": "FileUpload",
							"label": "Identity proof",
							"placeholder": "Choose an identity proof file",
							"required": False,
							"validation_rules": [
								{
									"type": "file_type",
									"value": "pdf,jpg,png",
									"message": "Use a PDF, JPG, or PNG file.",
								},
								{
									"type": "file_size",
									"value": 10,
									"message": "File must be no larger than 10 MB.",
								},
							],
						},
					],
				},
				{
					"id": "declarations",
					"title": "Declarations",
					"description": "Review and confirm the declarations.",
					"fields": [
						{
							"id": "accuracy-declaration",
							"type": "Checkbox",
							"label": "I confirm the information is accurate",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Confirm that the information is accurate.",
								}
							],
						},
						{
							"id": "credit-check-consent",
							"type": "Checkbox",
							"label": "I consent to a credit check",
							"required": True,
							"validation_rules": [
								{
									"type": "required",
									"message": "Consent is required to continue.",
								}
							],
						},
					],
				},
			],
			actions=[
				{"id": "save-draft", "label": "Save draft", "variant": "secondary"},
				{
					"id": "review-application",
					"label": "Review application",
					"variant": "ghost",
				},
				{
					"id": "submit-application",
					"label": "Submit application",
					"variant": "primary",
				},
				{"id": "cancel-application", "label": "Cancel", "variant": "danger"},
			],
			responsive_rules=[
				{
					"breakpoint": "768px",
					"behavior": "Stack multi-column field groups and actions vertically.",
				}
			],
		)
