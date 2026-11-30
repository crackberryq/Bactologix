// Locate statically rendered controls. Every suggested route is checked again on the live view.
module.exports = function renderSurfaces(ast) {
  const contexts = new WeakMap();
  const workspace = ast.body.find(node => node.type === 'ExportDefaultDeclaration')?.declaration;
  const body = workspace?.body?.body || [];
  const functions = new Map(body.filter(node => node.type === 'FunctionDeclaration')
                                .map(node => [node.id.name, node]));
  const read = node => node && typeof node === 'object' && typeof node.type === 'string';
  function children(node) {
    return Object.values(node).flatMap(value => Array.isArray(value) ? value.filter(read) : read(value) ? [value] : []);
  }

  function scan(node, visit) {
    if (!node || visit(node) === false) return;
    for (const child of children(node)) scan(child, visit);
  }
  const pageRenderers = new Map();
  const modalBranches = [];
  scan(functions.get('render')?.body, node => {
    if (node.type === 'MemberExpression' && node.object.type === 'ObjectExpression' &&
        node.property?.object?.name === 'U' && node.property.property?.name === 'view') {
      for (const entry of node.object.properties) {
        if (functions.has(entry.value?.name)) pageRenderers.set(entry.key.name || entry.key.value, entry.value.name);
      }
    }
  });
  function dialogs(test) {
    if (test.type === 'LogicalExpression') {
      const left = dialogs(test.left), right = dialogs(test.right);
      if (test.operator === '||') return left.length && right.length ? [...left, ...right] : [];
      if (test.operator === '&&') return [...left, ...right];
    }
    return test.type === 'BinaryExpression' && ['===','=='].includes(test.operator) &&
      test.left?.object?.name === 'm' && test.left?.property?.name === 'kind' &&
      typeof test.right.value === 'string' ? [test.right.value] : [];
  }
  scan(functions.get('renderModal')?.body, node => {
    if (node.type === 'IfStatement') {
      for (const name of dialogs(node.test)) modalBranches.push([name, node.consequent]);
    }
  });
  function mark(start, key, name) {
    const visited = new Set();
    function descend(node) {
      if (!node || visited.has(node)) return;
      visited.add(node);
      if (node.type === 'FunctionDeclaration') return;
      const record = contexts.get(node) || {};
      (record[key] ||= new Set()).add(name);
      contexts.set(node, record);
      if (node.type === 'CallExpression') {
        const callee = node.callee.name;
        // Rendering may attach event handlers or request a rerender. Neither is
        // evidence about the page on which a control is initially displayed.
        if (['addEventListener','then','catch','finally'].includes(node.callee.property?.name) ||
            ['setTimeout','setInterval','requestAnimationFrame','render','renderModal','request',
             'navigate','modal','writeRoute'].includes(callee)) return;
        if (functions.has(callee)) descend(functions.get(callee).body);
      }
      for (const child of children(node)) descend(child);
    }
    descend(start);
  }
  for (const [page, name] of pageRenderers) mark(functions.get(name).body, 'in_pages', page);
  for (const [dialog, node] of modalBranches) mark(node, 'in_dialogs', dialog);
  return node => Object.fromEntries(Object.entries(contexts.get(node) || {})
                                          .map(([key, names]) => [key, [...names].sort()]));
};

// Only a branch whose entire body opens one literal modal is an automatic
// intermediate step. A callback that changes data before opening a modal is
// still discoverable through opens_dialogs, but is never a transit edge.
module.exports.transitDialogs = function transitDialogs(ast) {
  const candidates = new Map();
  function ids(test) {
    if (test?.type === 'LogicalExpression' && test.operator === '||') {
      const left = ids(test.left), right = ids(test.right);
      return left.length && right.length ? [...left, ...right] : [];
    }
    return test?.type === 'BinaryExpression' && ['==','==='].includes(test.operator) &&
      test.left?.name === 'action' && typeof test.right.value === 'string' ? [test.right.value] : [];
  }
  function walk(node) {
    if (!node || typeof node !== 'object') return;
    if (node.type === 'IfStatement') {
      const actions = ids(node.test);
      const body = node.consequent.type === 'BlockStatement' ? node.consequent.body : [node.consequent];
      const call = body.length === 1 && body[0].expression;
      const safe = call?.type === 'CallExpression' && call.callee.name === 'modal' &&
        typeof call.arguments[0]?.value === 'string' &&
        call.arguments.slice(1).every(arg => ['Literal','Identifier'].includes(arg.type));
      for (const id of actions) {
        if (!candidates.has(id)) candidates.set(id, new Set());
        candidates.get(id).add(safe ? call.arguments[0].value : null);
      }
    }
    for (const value of Object.values(node)) {
      if (Array.isArray(value)) value.forEach(walk);
      else if (value?.type) walk(value);
    }
  }
  walk(ast);
  return Object.fromEntries([...candidates].filter(([, names]) => names.size === 1 && !names.has(null))
                                           .map(([id, names]) => [id, [...names]]));
};
