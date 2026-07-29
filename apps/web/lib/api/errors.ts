export class ApiNotFoundError extends Error {
  constructor(resource: string) {
    super(`${resource} not found`);
    this.name = "ApiNotFoundError";
  }
}
