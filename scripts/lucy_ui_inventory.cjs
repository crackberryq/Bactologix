// Build-time extractor only. Parse JavaScript as data; never evaluate app code.
const fs = require('node:fs');
let acorn;
try { acorn = require('acorn'); }
catch {
  // Node 18–24 ships Acorn with its own module loader. A separately installed
  // Acorn 8 also works on distributions that omit the bundled copy.
  acorn = require('internal/deps/acorn/acorn/dist/acorn');
}

const rows = [];
const keys = text => typeof text === 'string' && /^[a-zA-Z][a-zA-Z0-9_./-]*$/.test(text);
function strings(node) {
  if (node?.type === 'Literal' && typeof node.value === 'string') return [node.value];
  if (node?.type === 'ConditionalExpression') {
    return [...new Set([...strings(node.consequent), ...strings(node.alternate)])];
  }
  return [];
}
function members(node) {
  return node?.type === 'ArrayExpression' ? node.elements.flatMap(strings) : [];
}
function dialogNames(test) {
  if (test?.type === 'LogicalExpression' && test.operator === '&&') {
    return [...dialogNames(test.left), ...dialogNames(test.right)];
  }
  if (test?.type === 'BinaryExpression' && ['==','==='].includes(test.operator) &&
      test.left.object?.name === 'm' && test.left.property?.name === 'kind') {
    return strings(test.right);
  }
  return [];
}
function requestNames(expr, id) {
  if (expr?.type === 'ConditionalExpression') {
    const matched = actions(expr.test);
    if (matched.length) return requestNames(matched.includes(id) ? expr.consequent : expr.alternate, id);
  }
  if (expr?.name === 'action') return [id];
  if (expr?.callee?.object?.name === 'action' && ['replace','replaceAll'].includes(expr.callee.property?.name)
      && strings(expr.arguments[0])[0] === '-' && strings(expr.arguments[1])[0] === '_') {
    return [expr.callee.property.name === 'replace' ? id.replace('-','_') : id.replaceAll('-','_')];
  }
  return strings(expr);
}
function stringSum(node) {
  if (node?.type === 'Literal' && typeof node.value === 'string') return node.value;
  if (node?.type === 'BinaryExpression' && node.operator === '+') {
    const a=stringSum(node.left), b=stringSum(node.right);
    if (a!==null && b!==null) return a+b;
  }
  return null;
}
const explicitConfirm=new Set(), reviewOnly=new Set();
let confirmPattern;
let safeDialogs={};
function actions(test) {
  if (!test) return [];
  if (test.type === 'LogicalExpression') return [...actions(test.left), ...actions(test.right)];
  if (test.type === 'BinaryExpression' && ['==','==='].includes(test.operator)) {
    for (const [a,b] of [[test.left,test.right],[test.right,test.left]]) {
      if (['action','local'].includes(a?.name)) return strings(b);
    }
  }
  const callee = test.callee;
  if (callee?.property?.name === 'includes' && test.arguments[0]?.name === 'action') {
    return members(callee.object);
  }
  if (callee?.object?.name === 'action' && callee.property?.name === 'startsWith') {
    return strings(test.arguments[0]).map(prefix => prefix + '*');
  }
  return [];
}

for (const file of process.argv.slice(2)) {
  const source = fs.readFileSync(file, 'utf8');
  const ast = acorn.parse(source, {ecmaVersion:'latest', sourceType:'module', locations:true});
  const atSurface = file.endsWith('/workspace.js') ? require('./lucy_render_surfaces.cjs')(ast) : () => ({});
  if (file.endsWith('/workspace.js')) safeDialogs=require('./lucy_render_surfaces.cjs').transitDialogs(ast);
  const emit = (kind, id, node, details = {}) => {
    if (id && (kind === 'dynamic_sites' || keys(id) || kind === 'ui_action_families')) {
      rows.push({kind, id, source:file+':'+node.loc.start.line, ...details});
    }
  };
  function walk(node, owners=[], renderer='', dialogs=[]) {
    if (!node || typeof node.type !== 'string') return;
    if (node.type === 'FunctionDeclaration' && node.id) renderer=node.id.name;
    const renderInfo = {...(renderer ? {renderer} : {}), ...(dialogs.length ? {in_dialogs:dialogs} : {})};
    const controlSite = () => {
      const found=atSurface(node);
      return {...renderInfo, in_pages:found.in_pages||[], in_dialogs:[...new Set([...dialogs, ...(found.in_dialogs||[])])]};
    };
    if (node.type==='VariableDeclarator' && ['consequentialActions','reviewActions'].includes(node.id.name)) {
      const split=node.init?.arguments?.[0], words=stringSum(split?.callee?.object);
      if (!words || split.callee.property?.name!=='split') throw new Error('Review Lucy static confirmation inventory');
      const entries = node.id.name==='reviewActions' ? reviewOnly : explicitConfirm;
      for (const id of words.trim().split(/\s+/)) entries.add(id);
    }
    if (renderer==='consequence' && node.callee?.property?.name==='test' && node.arguments[0]?.name==='action' && node.callee.object.regex) {
      confirmPattern=node.callee.object.value;
    }
    if (node.type === 'IfStatement') {
      // Only the workspace dispatches data-action names; the Lucy transport also
      // uses a local variable named "action" for private workflow instructions.
      const ids = file.endsWith('/workspace.js') ? actions(node.test) : [];
      for (const id of ids) emit(id.endsWith('*')?'ui_action_families':'ui_actions', id, node);
      const opened=dialogNames(node.test);
      walk(node.test, owners, renderer, dialogs);
      walk(node.consequent, ids.length?ids:owners, renderer, opened.length?opened:dialogs);
      walk(node.alternate, owners, renderer, dialogs);
      return;
    }
    if (dialogs.length && node.type==='AssignmentExpression' && node.operator==='=' && ['title','desc'].includes(node.left.name)) {
      for (const dialog of dialogs) for (const literal of strings(node.right)) {
        emit('dialogs',dialog,node,node.left.name==='title' ? {label:literal} : {description:literal});
      }
    }
    if (node.type === 'VariableDeclarator' && node.id.name === 'navs') {
      for (const item of node.init.elements) {
        const [id,label] = item.elements;
        emit('navigation', id.value, item, {label:label.value});
      }
    }
    if (node.type === 'CallExpression') {
      const name = node.callee.name, [first,second] = node.arguments;
      const ids = strings(first);
      if (['btn','quiet','field','select','modal','navigate'].includes(name)) {
        const kind = {btn:'ui_actions',quiet:'ui_actions',field:'ui_fields',select:'ui_fields',modal:'dialogs',navigate:'navigation'}[name];
        // A literal prefix by itself does not identify a runtime-bound control.
        if (!ids.length || (first?.type === 'ConditionalExpression' && (!strings(first.consequent).length || !strings(first.alternate).length))) {
          emit('dynamic_sites', name, node, renderInfo);
        }
        for (const id of ids) {
          if (['modal','navigate'].includes(name)) {
            emit(kind,id,node);
            for (const owner of owners) emit(owner.endsWith('*')?'ui_action_families':'ui_actions',owner,node,
              name==='modal'?{opens_dialog:id}:{opens_page:id});
            continue;
          }
          const labels = ids.length === 1 ? strings(second) : [];
          const details = {...controlSite(), labels};
          if (name==='field') details.field_types=node.arguments[3]?strings(node.arguments[3]):['text'];
          if (name==='select') {
            details.field_types=['select'];
            details.choices=(node.arguments[2]?.elements||[]).flatMap(option => strings(option?.elements?.[1]));
          }
          emit(kind, id, node, details);
        }
      }
      if (name === 'request') {
        for (const id of owners) {
          for (const target of requestNames(first,id)) {
            const request_fields=(second?.properties||[]).filter(p=>p.type==='Property' && !p.computed)
                .map(p=>p.key.name||p.key.value).filter(keys);
            emit(id.endsWith('*')?'ui_action_families':'ui_actions',id,node,{backend_request:target,request_fields});
          }
        }
        if (!ids.length && !owners.length) emit('dynamic_sites', 'request',node, renderInfo);
      }
    }
    if (node.type === 'BinaryExpression' && ['==','==='].includes(node.operator)) {
      const left = node.left, ids = strings(node.right);
      if (left?.object?.name==='m' && left.property?.name==='kind') {
        for (const id of ids) emit('dialogs',id,node);
      }
      if (left?.object?.name==='U' && left.property?.name==='view') {
        for (const id of ids) emit('navigation',id,node);
      }
    }
    // Preserve surrounding HTML when a condition, value or icon interrupts a
    // template tag. The marker cannot become a valid literal ID or label.
    const fragment = node.type === 'Literal' && typeof node.value === 'string' ? node.value
                     : node.type === 'TemplateLiteral' ? node.quasis.map(q => q.value.raw).join('¤') : null;
    if (fragment && fragment.includes('<')) {
      for (const tag of fragment.matchAll(/<(button|input|select|textarea|a)\b([^<>]*)/gi)) {
        const attr = name => tag[2].match(new RegExp('\\b'+name+'=["\\x27]([a-zA-Z][a-zA-Z0-9_-]*)["\\x27]'))?.[1];
        const attrLabel=tag[2].match(/\b(?:aria-label|title|placeholder)=["']([^"'`$<>¤]{1,100})["']/i)?.[1];
        const tail=fragment.slice(tag.index+tag[0].length);
        const inline=tail.match(/^>\s*(?:<span>\s*)?([^<¤]{1,120})\s*(?:<\/span>\s*)?<\/(?:button|a|label)>/i)?.[1];
        const label=(attrLabel || inline)?.replace(/\s+/g,' ').replaceAll('&amp;','&').trim();
        const rendered=controlSite();
        emit('ui_actions',attr('data-action'),node,{...rendered, label});
        emit('navigation',attr('data-nav'),node,{...rendered, label});
        const tagName=tag[1].toLowerCase();
        if (['input','select','textarea'].includes(tagName)) {
          const type=tagName==='input'?(attr('type')||'text'):tagName;
          emit('ui_fields',attr('id'),node,{...rendered,label,field_types:[type]});
        }
      }
    }
    for (const [key,value] of Object.entries(node)) {
      if (key === 'loc') continue;
      if (Array.isArray(value)) value.forEach(child => walk(child,owners,renderer,dialogs));
      else if (value && typeof value === 'object') walk(value,owners,renderer,dialogs);
    }
  }
  walk(ast);
}
if (process.argv.slice(2).some(path=>path.endsWith('/lucy_controls.js')) && (!confirmPattern || !explicitConfirm.size || !reviewOnly.size)) {
  throw new Error('Review Lucy confirmation extraction against lucy_controls.js');
}
for (const row of rows) {
  if (row.kind==='ui_actions') {
    if (Object.hasOwn(safeDialogs, row.id)) row.transit_dialogs=safeDialogs[row.id];
    if (reviewOnly.has(row.id)) row.review_policy='review_opener';
    else if (explicitConfirm.has(row.id) || confirmPattern?.test(row.id)) row.review_policy='action_confirmation';
    else if (row.id==='save-sequence') row.review_policy='label_dependent';
  }
}
process.stdout.write(JSON.stringify(rows));
