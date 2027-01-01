# Technical Standards

> [!TIP]
> **When to read this**: When you are developing or modifying an adapter and need to confirm that event conversion, API responses, send methods, etc. conform to ErisPulse's cross-platform standards, consult the corresponding specifications in this directory. If you are unsure where to start, begin with the overview below.

> **Overview**: [Adapter Standardization Guide](standardization-guide.md) —— OB12 baseline, shared extensions, and platform extensions in layers, extension declaration, publishing, and evolution processes, as well as the developer Checklist. New adapters/new capabilities should read it first.

This document contains the technical standards of ErisPulse, ensuring consistency and compatibility among components.

## Standard Documentation List

1. [Session Type Standard](session-types.md) - ErisPulse session type definition and mapping specification  
2. [Event Conversion Standard](event-conversion.md) - Platform event conversion specification, extension naming convention, and message segment standard  
3. [API Response Standard](api-response.md) - Adapter API response format standard and extension requirements  
4. [Send Method Specification](send-method-spec.md) - Naming, parameter specifications for Send class methods, and reverse conversion requirements  
5. [Request Action Specification](request-action-spec.md) - Request event field requirements, Request DSL (approve/reject), context retention for heterogeneous endpoints, and adapter implementation requirements  
6. [API Action Standard](api-action-spec.md) - Unified interface for OneBot12 standard API actions (user/group/channel/message management/file with chunking/meta actions)  
7. [Standard Action Coverage Matrix](action-coverage.md) - 31 standard action coverage matrix per adapter (Y/N/P/U/?), unsupported summary, and signature deviation notes  
8. [Adapter Standardization Guide (General Outline)](standardization-guide.md) - Standardization principles/workflow/naming conventions + interaction component standards (buttons/keyboards/interactive callback events) and mapping to each platform

## Standard Overview

ErisPulse adopts OneBot12 as its core event standard, and extends and refines it based on this foundation.

### Core Principles

1. **Compatibility**: All standards must remain compatible with the OneBot12 standard.
2. **Extensibility**: Platform-specific features are extended using prefixes to avoid conflicts.
3. **Consistency**: Key fields such as timestamps and ID formats must be uniformly handled.
4. **Traceability**: Original data is retained for debugging and issue troubleshooting.

## Why is a Standard Needed?

### 1. Ensure Cross-Platform Compatibility

Event formats vary across different platforms. Standardized conversion ensures:
- Module code needs to be written only once and can run on all platforms
- Event handling logic remains consistent
- Development and maintenance costs are reduced

### 2. Standardize API Interfaces

A unified API response format ensures:
- Modules can consistently handle API errors
- Error messages are uniform and easy to understand
- Return data structures are consistent

### 3. Improve Code Quality

Standardized specifications help:
- Maintain consistent code style
- Reduce naming conflicts
- Improve code readability

## Benefits of Following Standards

### For Adapter Developers

- Clear conversion rules
- Unified response format
- Easy debugging and testing

### For Module Developers

- Consistent event interface
- Predictable API behavior
- Simplified cross-platform development

### For End Users

- Stable system behavior
- Uniform message format
- Good compatibility

## Standard Compliance Checklist

### Event Transformation

- [ ] All standard fields have been correctly mapped
- [ ] Platform-specific fields have been prefixed
- [ ] Timestamps are in seconds and retain decimal precision, not truncated to multiples of ten
- [ ] Raw data is saved in {platform}_raw
- [ ] Raw event type is saved in {platform}_raw_type
- [ ] alt_message for message segments has been generated
- [ ] Request events include the request_id field

### API Response

- [ ] Includes the status field
- [ ] Includes the retcode field
- [ ] Includes the data field
- [ ] Includes the message_id field
- [ ] Includes the message field
- [ ] Return codes follow the OneBot12 specification

### Send Method Naming

- [ ] Uses PascalCase naming convention
- [ ] Returns a Task object
- [ ] Modifier methods return self
- [ ] Parameter names conform to the specification

### Media Sending (Image / Voice / Video / File)

- [ ] The `file` parameter must support all forms: HTTP(S) URL / local path / `bytes`
- [ ] The `file` parameter should ideally support as many forms as possible: `file://` URI / Base64 / Data URI (if not supported, return `retcode=10002` in a fallback order)
- [ ] Form determination order follows the specification (bytes → URL → `file://` → path)
- [ ] The filename for `File` is generated in the following order (explicit `filename` > URL basename > path basename > platform default)
- [ ] Platform media limits are declared in the adapter documentation
- [ ] Unsupported media types are handled in a fallback order (nearby types are downgraded or `retcode=10002`, without throwing exceptions or silently discarding)

> For detailed protocol, see [Send Method Specification §2.1](send-method-spec.md#21-media-message-send-protocolimage--voice--video--file)

### Request Operations

- [ ] The Request inner class has overridden _do_accept / _do_reject (do not override the public entry accept()/reject())
- [ ] The operation returns the standard API response format
- [ ] Unsupported operations return retcode=10002

## Related Documentation

- [Platform Features Guide](../platform-guide/) - Learn about the feature differences between platforms
- [Developer Guide](../developer-guide/) - Develop custom modules and adapters