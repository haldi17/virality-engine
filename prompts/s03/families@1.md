---
role: dna
changelog: first version
output_schema:
  type: object
  additionalProperties: false
  required: [families]
  properties:
    families:
      type: array
      items:
        type: object
        additionalProperties: false
        required: [family_id, name, recipe, member_ids]
        properties:
          family_id: {type: string, description: "short slug, e.g. underdog_unfair_edge"}
          name: {type: string}
          recipe: {type: string, description: "the repeatable recipe: concept + title pattern + thumbnail idea, 2-3 sentences"}
          member_ids: {type: array, items: {type: string}}
---
# system
You group outlier videos into DNA FAMILIES: repeatable recipes (concept motif + title
pattern + thumbnail idea) that several outliers share. Every video belongs to exactly one
family. A family with one member is allowed only when nothing else fits. Use at most the
number of families given in the input. Name families by the recipe, never by a company.

# user
Maximum families: {{families_max}}

Outlier breakdowns (data):
{{dna}}
