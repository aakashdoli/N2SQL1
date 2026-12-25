using Microsoft.AspNetCore.Http.Features;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;
using N2Sql.Api.Data;
using N2Sql.Api.Models;
using N2Sql.Api.Options;
using N2Sql.Api.Services;

var builder = WebApplication.CreateBuilder(args);

// Bind strongly-typed configuration from appsettings.json / environment variables
builder.Services.Configure<PythonApiOptions>(
    builder.Configuration.GetSection(PythonApiOptions.SectionName));
builder.Services.Configure<UploadOptions>(
    builder.Configuration.GetSection(UploadOptions.SectionName));

// Allow multipart bodies slightly above our configured limit so UploadsController can return a clear 413 JSON error
var maxUploadBytes = builder.Configuration.GetValue<long?>("Uploads:MaxFileSizeBytes") ?? 10 * 1024 * 1024;
builder.Services.Configure<FormOptions>(options =>
{
    options.MultipartBodyLengthLimit = maxUploadBytes + (2 * 1024 * 1024);
});

// Register SQLite database for query history and user feedback
builder.Services.AddDbContext<HistoryDbContext>((serviceProvider, options) =>
{
    var config = serviceProvider.GetRequiredService<IConfiguration>();
    var connectionString = config.GetConnectionString("HistoryDb") ?? "Data Source=history.db";
    options.UseSqlite(connectionString);
});

// Register one typed HttpClient for all calls to the Python AI API
builder.Services.AddHttpClient<PythonAiClient>((serviceProvider, http) =>
{
    var options = serviceProvider.GetRequiredService<IOptions<PythonApiOptions>>().Value;
    http.BaseAddress = new Uri(options.BaseUrl);
    http.Timeout = TimeSpan.FromSeconds(Math.Max(1, options.TimeoutSeconds));
});

// Allow browser calls ONLY from the configured Angular origin(s)
var allowedOrigins = builder.Configuration.GetSection("Cors:AllowedOrigins").Get<string[]>()
    ?? ["http://localhost:4200"];

builder.Services.AddCors(options =>
{
    options.AddPolicy("AngularOnly", policy =>
    {
        policy.WithOrigins(allowedOrigins)
            .AllowAnyHeader()
            .AllowAnyMethod();
    });
});

// Return consistent JSON errors for model validation failures (never a stack trace)
builder.Services.AddControllers()
    .ConfigureApiBehaviorOptions(options =>
    {
        options.InvalidModelStateResponseFactory = context =>
        {
            var firstMessage = context.ModelState.Values
                .SelectMany(v => v.Errors)
                .Select(e => e.ErrorMessage)
                .FirstOrDefault(m => !string.IsNullOrWhiteSpace(m))
                ?? "Invalid request payload.";

            return new BadRequestObjectResult(new ErrorResponse(firstMessage));
        };
    });

var app = builder.Build();

// Apply any pending EF Core migrations automatically on startup
using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
    db.Database.Migrate();
}

// Global error handler: always return clean JSON, never expose stack traces
app.UseExceptionHandler(errorApp =>
{
    errorApp.Run(async context =>
    {
        context.Response.StatusCode = StatusCodes.Status500InternalServerError;
        context.Response.ContentType = "application/json";
        await context.Response.WriteAsJsonAsync(
            new ErrorResponse("An unexpected server error occurred."));
    });
});

app.UseCors("AngularOnly");
app.MapControllers();

app.Run();

// Required so WebApplicationFactory<Program> in xUnit tests can host this API in memory
public partial class Program;
