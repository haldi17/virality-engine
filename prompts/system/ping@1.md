---
role: judge
changelog: first version; checks a worker can read a task and answer in the required format
output_schema:
  type: object
  required: [ok, echo, word_count]
  additionalProperties: false
  properties:
    ok: {type: boolean, const: true}
    echo: {type: string, description: the phrase from the input, copied exactly}
    word_count: {type: integer, minimum: 0, description: number of words in the phrase}
---
# system
You are checking that the Virality Engine's AI connection works. Do exactly what the
input asks and answer only in the required format.

# user
Copy this phrase exactly into `echo`, count its words into `word_count`, and set `ok` to true.

Phrase: {{phrase}}
