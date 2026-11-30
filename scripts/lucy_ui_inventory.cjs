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
  const emit = (kind, id, node, details = {}) => {
    if (id && (kind === 'dynamic_sites' || keys(id) || kind === 'ui_action_families')) {
      rows.push({kind, id, source:file+':'+node.loc.start.line, ...details});
    }
  };
  function walk(node, owners=[]) {
    if (!node || typeof node.type !== 'string') return;
    if (node.type === 'IfStatement') {
      const ids = actions(node.test);
      for (const id of ids) emit(id.endsWith('*')?'ui_action_families':'ui_actions', id, node);
      walk(node.test, owners);
      walk(node.consequent, ids.length?ids:owners);
      walk(node.alternate, owners);
      return;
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
      if (['btn','field','select','modal','navigate'].includes(name)) {
        const kind = {btn:'ui_actions',field:'ui_fields',select:'ui_fields',modal:'dialogs',navigate:'navigation'}[name];
        // A literal prefix by itself does not identify a runtime-bound control.
        if (!ids.length || (first?.type === 'ConditionalExpression' && (!strings(first.consequent).length || !strings(first.alternate).length))) {
          emit('dynamic_sites', name, node);
        }
        const label = ['btn','field','select'].includes(name) && ids.length === 1 && second?.type === 'Literal' &&
                      typeof second.value === 'string' ? second.value : null;
        for (const id of ids) emit(kind, id, node, label ? {label} : {});
      }
      if (name === 'request') {
        for (const id of owners) {
          let names = ids;
          if (first?.name === 'action') names = [id];
          if (first?.callee?.object?.name === 'action' && ['replace','replaceAll'].includes(first.callee.property?.name)
              && strings(first.arguments[0])[0] === '-' && strings(first.arguments[1])[0] === '_') {
            names = [first.callee.property.name === 'replace' ? id.replace('-','_') : id.replaceAll('-','_')];
          }
          for (const target of names) {
            emit(id.endsWith('*')?'ui_action_families':'ui_actions',id,node,{backend_request:target});
          }
        }
        if (!ids.length && !owners.length) emit('dynamic_sites', 'request',node);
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
    const fragment = node.type === 'Literal' && typeof node.value === 'string' ? node.value
                     : node.type === 'TemplateElement' ? node.value.raw : null;
    if (fragment && fragment.includes('<')) {
      for (const tag of fragment.matchAll(/<(button|input|select|textarea|a)\b([^<>]*)/gi)) {
        const attr = name => tag[2].match(new RegExp('\\b'+name+'=["\\x27]([a-zA-Z][a-zA-Z0-9_-]*)["\\x27]'))?.[1];
        emit('ui_actions',attr('data-action'),node);
        emit('navigation',attr('data-nav'),node);
        if (['input','select','textarea'].includes(tag[1].toLowerCase())) emit('ui_fields',attr('id'),node);
      }
    }
    for (const [key,value] of Object.entries(node)) {
      if (key === 'loc') continue;
      if (Array.isArray(value)) value.forEach(child => walk(child,owners));
      else if (value && typeof value === 'object') walk(value,owners);
    }
  }
  walk(ast);
}
process.stdout.write(JSON.stringify(rows));
