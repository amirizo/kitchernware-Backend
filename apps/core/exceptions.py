from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status


def custom_exception_handler(exc, context):
    """
    Custom exception handler for consistent API error responses
    """
    # Call REST framework's default exception handler first
    response = exception_handler(exc, context)
    
    # If we have a response, customize the error format
    if response is not None:
        # Get the original error data
        error_data = response.data
        
        # Create consistent error response structure
        custom_response = {
            "success": False,
            "status_code": response.status_code,
            "error": {
                "code": get_error_code(response.status_code, exc),
                "message": get_error_message(error_data, response.status_code),
            }
        }
        
        # Add field validation errors if they exist
        if isinstance(error_data, dict) and response.status_code == 400:
            # Check if this is field validation errors
            field_errors = {}
            for key, value in error_data.items():
                if isinstance(value, list):
                    field_errors[key] = value
            
            if field_errors:
                custom_response["error"]["field_errors"] = field_errors
                custom_response["error"]["message"] = "Validation failed for one or more fields"
        
        response.data = custom_response
    
    return response


def get_error_code(status_code, exc):
    """
    Get appropriate error code based on status code and exception
    """
    error_codes = {
        400: "VALIDATION_ERROR",
        401: "AUTHENTICATION_REQUIRED", 
        403: "PERMISSION_DENIED",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        429: "RATE_LIMIT_EXCEEDED",
        500: "INTERNAL_SERVER_ERROR"
    }
    
    return error_codes.get(status_code, "UNKNOWN_ERROR")


def get_error_message(error_data, status_code):
    """
    Get user-friendly error message
    """
    if isinstance(error_data, dict):
        # Handle DRF error format
        if 'detail' in error_data:
            return str(error_data['detail'])
        elif 'non_field_errors' in error_data:
            return str(error_data['non_field_errors'][0]) if error_data['non_field_errors'] else "Validation error"
        
        # Handle field validation errors
        if status_code == 400:
            return "Validation failed for one or more fields"
    
    elif isinstance(error_data, list):
        return str(error_data[0]) if error_data else "An error occurred"
    
    elif isinstance(error_data, str):
        return error_data
    
    # Default messages based on status code
    default_messages = {
        400: "Bad request",
        401: "Authentication required",
        403: "Permission denied", 
        404: "Resource not found",
        405: "Method not allowed",
        409: "Resource conflict",
        429: "Too many requests",
        500: "Internal server error"
    }
    
    return default_messages.get(status_code, "An error occurred")
