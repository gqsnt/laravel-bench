<?php
declare(strict_types=1);

namespace App\Http\Requests;

use Closure;
use Contract;
use Illuminate\Contracts\Validation\Validator;
use Illuminate\Foundation\Http\FormRequest;
use Illuminate\Http\Exceptions\HttpResponseException;

final class StoreChirp extends FormRequest
{
    public function authorize(): bool
    {
        return true;
    }

    protected function prepareForValidation(): void
    {
        $this->merge(['body' => Contract::trimBody($this->json('body'))]);
    }

    public function validationData(): array
    {
        return $this->json()->all();
    }

    public function rules(): array
    {
        return [
            'author_id' => ['required', static function (string $attribute, mixed $value, Closure $fail): void {
                if (!is_int($value) || $value < 1) {
                    $fail('The author ID must be a positive integer.');
                }
            }],
            'body' => ['required', 'string', static function (string $attribute, mixed $value, Closure $fail): void {
                if (!Contract::validBody($value)) {
                    $fail('The body must contain 1 to 280 characters.');
                }
            }],
        ];
    }

    protected function failedValidation(Validator $validator): void
    {
        throw new HttpResponseException(response()->json(['error' => 'validation'], 422));
    }
}
